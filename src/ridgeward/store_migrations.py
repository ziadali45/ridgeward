"""Migration runner for the SQLite store.

Split from ``store``: applying the contiguous migration list,
verifying an existing database against it, and splitting
migration SQL into complete statements. The store itself keeps
the connection, transaction boundaries, and audited writes.
"""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from ridgeward import timeutil
from ridgeward.errors import DatabaseNotInitializedError, EnvironmentError_
from ridgeward.migrations import MIGRATIONS, SCHEMA_VERSION

if TYPE_CHECKING:
    from ridgeward.store import Store


def table_names(conn: sqlite3.Connection) -> set[str]:
    """Every table present, for schema checks on any connection."""
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {str(row[0]) for row in rows}


def read_schema_version(conn: sqlite3.Connection) -> int:
    """The recorded schema version, 0 when the meta row is absent.

    One reader for the store, backup validation, and health, so
    the three can never disagree about which schema a file holds.
    Index access serves both row factories and plain tuples.
    """
    row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
    return int(row[0]) if row is not None else 0


def verify_schema(store: Store) -> None:
    tables = table_names(store.conn)
    if "meta" not in tables:
        raise DatabaseNotInitializedError(
            f"{store.db_path} is not a Ridgeward database; run 'ridgeward init' first"
        )
    version = store.schema_version()
    if version > SCHEMA_VERSION:
        raise EnvironmentError_(
            f"database schema version {version} is newer than this tool "
            f"supports ({SCHEMA_VERSION}); upgrade Ridgeward"
        )
    if version < SCHEMA_VERSION:
        migrate(store)


def migrate(store: Store) -> None:
    versions = [version for version, _ in MIGRATIONS]
    if versions != list(range(1, len(versions) + 1)):
        raise EnvironmentError_("migration list is not contiguous")
    tables = table_names(store.conn)
    current = store.schema_version() if "meta" in tables else 0
    # Migrations are schema mechanics, not domain mutations: they
    # run before any principal can exist.
    store._migrating = True
    try:
        apply_migrations(store, current)
    finally:
        store._migrating = False


def apply_migrations(store: Store, current: int) -> None:
    for version, sql in MIGRATIONS:
        if version <= current:
            continue
        with store.write_transaction():
            # executescript would commit the transaction first, so run
            # statements individually to keep the migration atomic.
            for statement in split_statements(sql):
                store.conn.execute(statement)
            store.conn.execute(
                "INSERT INTO meta(key, value) VALUES('schema_version', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(version),),
            )
            if version == 1:
                store.conn.execute(
                    "INSERT OR IGNORE INTO meta(key, value) VALUES('created_at', ?)",
                    (timeutil.now_stamp(),),
                )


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
