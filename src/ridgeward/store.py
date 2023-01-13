"""SQLite store: connection, migrations, and transaction boundaries.

One transaction boundary per multi-row write. ``write_transaction`` issues
``BEGIN IMMEDIATE`` so check-then-write rules re-read inside the lock;
nested calls join the outer transaction instead of committing early.
The database file is created with 0600 permissions: it holds member
contact details and incident records.
"""

from __future__ import annotations

import contextlib
import os
import re
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Protocol

from ridgeward import audit, timeutil
from ridgeward.errors import (
    AuthorizationError,
    DatabaseNotInitializedError,
    EnvironmentError_,
)
from ridgeward.migrations import MIGRATIONS, SCHEMA_VERSION


class PrincipalLike(Protocol):
    """An authenticated actor: name plus role, set by the CLI."""

    @property
    def actor(self) -> str: ...

    @property
    def role(self) -> str: ...


class Store:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._conn: sqlite3.Connection | None = None
        self._depth = 0
        # Authorization is enforced by default, fail closed: a store
        # writes only for an authenticated principal with a mutating
        # role, or during bootstrap of the first admin. The CLI arms
        # the principal via auth.prepare; in-process callers must
        # bootstrap/authenticate the same way.
        self.auth_enforced = True
        self.bootstrap_open = False
        self._migrating = False
        self.principal: PrincipalLike | None = None

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise EnvironmentError_("store is not open")
        return self._conn

    def open(self, *, create: bool = False) -> Store:
        exists = self.db_path.exists()
        if not exists and not create:
            raise DatabaseNotInitializedError(
                f"no Ridgeward database at {self.db_path}; run 'ridgeward init' first"
            )
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        if not exists:
            # Create empty with tight permissions before SQLite writes to it.
            fd = os.open(self.db_path, os.O_CREAT | os.O_WRONLY, 0o600)
            os.close(fd)
        conn = sqlite3.connect(self.db_path, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA busy_timeout = 5000")
        self._conn = conn
        if create:
            self._migrate()
        else:
            self._verify_schema()
        self._tighten_permissions()
        return self

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _tighten_permissions(self) -> None:
        # Some filesystems cannot store POSIX modes; see SECURITY.md.
        with contextlib.suppress(OSError):
            self.db_path.chmod(0o600)

    def schema_version(self) -> int:
        row = self.conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        if row is None:
            return 0
        return int(row["value"])

    def _table_names(self) -> set[str]:
        rows = self.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        return {str(row["name"]) for row in rows}

    def _verify_schema(self) -> None:
        tables = self._table_names()
        if "meta" not in tables:
            raise DatabaseNotInitializedError(
                f"{self.db_path} is not a Ridgeward database; run 'ridgeward init' first"
            )
        version = self.schema_version()
        if version > SCHEMA_VERSION:
            raise EnvironmentError_(
                f"database schema version {version} is newer than this tool "
                f"supports ({SCHEMA_VERSION}); upgrade Ridgeward"
            )
        if version < SCHEMA_VERSION:
            self._migrate()

    def _migrate(self) -> None:
        versions = [version for version, _ in MIGRATIONS]
        if versions != list(range(1, len(versions) + 1)):
            raise EnvironmentError_("migration list is not contiguous")
        tables = self._table_names()
        current = self.schema_version() if "meta" in tables else 0
        # Migrations are schema mechanics, not domain mutations: they
        # run before any principal can exist.
        self._migrating = True
        try:
            self._apply_migrations(current)
        finally:
            self._migrating = False

    def _apply_migrations(self, current: int) -> None:
        for version, sql in MIGRATIONS:
            if version <= current:
                continue
            with self.write_transaction():
                # executescript would commit the transaction first, so run
                # statements individually to keep the migration atomic.
                for statement in split_statements(sql):
                    self.conn.execute(statement)
                self.conn.execute(
                    "INSERT INTO meta(key, value) VALUES('schema_version', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (str(version),),
                )
                if version == 1:
                    self.conn.execute(
                        "INSERT OR IGNORE INTO meta(key, value) VALUES('created_at', ?)",
                        (timeutil.now_stamp(),),
                    )

    def audit(
        self,
        actor: str,
        action: str,
        entity: str,
        entity_id: int | None,
        detail: dict[str, object] | None = None,
    ) -> None:
        """Record a mutation in the audit trail on this connection.

        One home for the audit call every write path makes, so domain
        modules state who/what instead of threading the connection.
        """
        if (
            self.auth_enforced
            and not self.bootstrap_open
            and self.principal is not None
            and actor != self.principal.actor
        ):
            raise AuthorizationError(
                f"audit actor {actor} does not match authenticated actor {self.principal.actor}",
                code="authorization_denied",
            )
        audit.record(self.conn, actor, action, entity, entity_id, detail)

    def insert_audited(
        self,
        actor: str,
        action: str,
        entity: str,
        sql: str,
        values: tuple[object, ...],
        detail: dict[str, object] | Callable[[int], dict[str, object]] | None = None,
        *,
        entity_id: int | None = None,
    ) -> int:
        """Insert one row and audit it as a single mechanics step.

        Every create path used to repeat insert-then-audit with the
        ids threaded between them; the literal SQL, values, and
        detail stay explicit at the call site, only the pairing
        lives here. The audit names the new row unless the caller
        states the parent entity it belongs to, and the detail may
        be a function of the new id when the audit names it. Runs
        inside the caller's write transaction.
        """
        cursor = self.conn.execute(sql, values)
        new_id = int(cursor.lastrowid or 0)
        resolved = detail(new_id) if callable(detail) else detail
        self.audit(actor, action, entity, new_id if entity_id is None else entity_id, resolved)
        return new_id

    def execute_audited(
        self,
        actor: str,
        action: str,
        entity: str,
        entity_id: int | None,
        sql: str,
        values: tuple[object, ...] = (),
        detail: dict[str, object] | None = None,
    ) -> None:
        """Run one update and audit it as a single mechanics step.

        The update counterpart of ``insert_audited``: domain writes
        that moved a row and then audited the move state the SQL,
        values, and detail once, in one call. Runs inside the
        caller's write transaction.
        """
        self.conn.execute(sql, values)
        self.audit(actor, action, entity, entity_id, detail)

    def insert_register(
        self,
        actor: str,
        entity: str,
        sql: str,
        values: tuple[object, ...],
        code: str,
    ) -> int:
        """Insert one coded register row and audit its creation.

        Every register create ends the same way: notes, then equal
        created/updated stamps, audited as ``create`` with the code
        as detail. Call sites state entity, SQL (ending ``notes,
        created_at, updated_at)``), domain values, and the code;
        the shared tail lives here. Runs inside the caller's write
        transaction.
        """
        stamp = timeutil.now_stamp()
        return self.insert_audited(
            actor, "create", entity, sql, (*values, stamp, stamp), {"code": code}
        )

    def _authorize_write(self) -> None:
        """Fail closed: armed stores write only for mutating roles."""
        if not self.auth_enforced or self.bootstrap_open or self._migrating:
            return
        principal = self.principal
        if principal is None:
            raise AuthorizationError(
                "mutations require an authenticated actor: run "
                "'ridgeward auth bootstrap' first, then pass --actor with "
                "RIDGEWARD_ACTOR_SECRET set",
                code="authentication_required",
            )
        if principal.role not in ("admin", "operator"):
            raise AuthorizationError(
                f"actor {principal.actor} has role {principal.role} and may not mutate",
                code="authorization_denied",
            )

    @contextmanager
    def write_transaction(self) -> Iterator[None]:
        if self._depth == 0:
            self._authorize_write()
        if self._depth > 0:
            self._depth += 1
            try:
                yield
            finally:
                self._depth -= 1
            return
        self.conn.execute("BEGIN IMMEDIATE")
        self._depth = 1
        try:
            yield
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        else:
            self.conn.execute("COMMIT")
        finally:
            self._depth = 0

    @contextmanager
    def savepoint(self, name: str) -> Iterator[None]:
        # Savepoint names cannot be bound parameters; only a plain
        # identifier may reach the SQL text.
        if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
            raise EnvironmentError_(f"invalid savepoint name {name!r}")
        self.conn.execute(f"SAVEPOINT {name}")
        try:
            yield
        except BaseException:
            self.conn.execute(f"ROLLBACK TO SAVEPOINT {name}")
            self.conn.execute(f"RELEASE SAVEPOINT {name}")
            raise
        else:
            self.conn.execute(f"RELEASE SAVEPOINT {name}")


def split_statements(sql: str) -> list[str]:
    """Split migration SQL into complete statements.

    Uses sqlite3.complete_statement, so semicolons inside string
    literals or trigger bodies do not split a statement early the way
    a literal text split would. A trailing fragment without a closing
    semicolon is returned as its own statement so it fails loudly at
    execution instead of being dropped.
    """
    statements: list[str] = []
    buffer = ""
    for line in sql.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            if buffer.strip():
                statements.append(buffer.strip())
            buffer = ""
    if buffer.strip():
        statements.append(buffer.strip())
    return statements
