"""Actor authentication and role authorization, fail closed.

Bootstrap creates the first admin credential; until then the CLI
refuses every mutation except bootstrap itself. After bootstrap,
every mutation requires an authenticated actor: the actor name from
``--actor``/``RIDGEWARD_ACTOR`` plus a secret supplied only through
the ``RIDGEWARD_ACTOR_SECRET`` environment variable or an interactive
prompt — never argv, never logged, never stored. Secrets are kept
as salted PBKDF2-HMAC-SHA256 hashes.

Roles: ``viewer`` may not mutate, ``operator`` may run domain
mutations, ``admin`` may also manage credentials. Reads stay open
to anyone who can open the database file; file permissions remain
the boundary for reads, and SECURITY.md says so plainly.

Enforcement lives at the store boundary and is on by default:
``Store.write_transaction`` refuses to open a write for an
unauthenticated or read-only principal, whether the caller is the
CLI or in-process domain code. The only write allowed without a
principal is bootstrap of the first admin.
"""

from __future__ import annotations

import getpass
import hashlib
import hmac
import os
import sqlite3
import sys
from dataclasses import dataclass
from pathlib import Path

from ridgeward import timeutil, validation
from ridgeward.errors import AuthorizationError, ConflictError, NotFoundError, ValidationError
from ridgeward.store import PrincipalLike, Store

ROLES = ("admin", "operator", "viewer")
MUTATING_ROLES = ("admin", "operator")
SECRET_ENV_VAR = "RIDGEWARD_ACTOR_SECRET"
NEW_SECRET_ENV_VAR = "RIDGEWARD_ACTOR_SECRET_NEW"
MIN_SECRET_LENGTH = 12
PBKDF2_ITERATIONS = 600_000
_SALT_BYTES = 16

# Verified (database, actor, secret digest, credential updated_at) for
# this process, so a long-lived embedding does not re-run PBKDF2 on
# every command. The secret itself is never kept, only its digest.
_VERIFIED: set[tuple[str, str, bytes, str]] = set()


@dataclass(frozen=True)
class Principal:
    actor: str
    role: str


def credential_count(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT COUNT(*) AS n FROM actor_credentials").fetchone()
    return int(row["n"])


def _hash_secret(secret: str, salt: bytes, iterations: int) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", secret.encode("utf-8"), salt, iterations)


def _require_secret(secret: str | None, *, env_var: str = SECRET_ENV_VAR) -> str:
    if secret is None or secret == "":
        raise AuthorizationError(
            f"a secret is required via {env_var} (never pass it as an argument)",
            code="authentication_required",
        )
    if len(secret) < MIN_SECRET_LENGTH:
        raise ValidationError(
            f"secret must be at least {MIN_SECRET_LENGTH} characters",
            code="secret_too_short",
        )
    return secret


def secret_from_environment(env_var: str = SECRET_ENV_VAR, *, prompt: bool = True) -> str | None:
    """The actor secret from the environment, or a prompt on a TTY."""
    secret = os.environ.get(env_var)
    if secret:
        return secret
    if prompt and sys.stdin.isatty():
        return getpass.getpass("Actor secret: ") or None
    return None


def _insert_credential(
    store: Store, actor: str, role: str, secret: str, *, audit_actor: str
) -> dict[str, object]:
    salt = os.urandom(_SALT_BYTES)
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        store.execute_audited(
            audit_actor,
            "create",
            "actor_credential",
            None,
            "INSERT INTO actor_credentials(actor, role, salt, secret_hash, "
            "iterations, enabled, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 1, ?, ?)",
            (
                actor,
                role,
                salt,
                _hash_secret(secret, salt, PBKDF2_ITERATIONS),
                PBKDF2_ITERATIONS,
                stamp,
                stamp,
            ),
            {"actor": actor, "role": role},
        )
    return {"actor": actor, "role": role, "enabled": True, "created_at": stamp}


def bootstrap(store: Store, actor: str, secret: str | None) -> dict[str, object]:
    """Create the first admin. Refused once any credential exists."""
    clean_actor = validation.require_actor(actor)
    clean_secret = _require_secret(secret)
    if credential_count(store.conn) > 0:
        raise AuthorizationError(
            "bootstrap is closed: credentials already exist; an admin must add further actors",
            code="bootstrap_closed",
        )
    store.bootstrap_open = True
    try:
        created = _insert_credential(
            store, clean_actor, "admin", clean_secret, audit_actor=clean_actor
        )
    finally:
        store.bootstrap_open = False
    store.principal = Principal(clean_actor, "admin")
    return created


def require_admin(store: Store) -> PrincipalLike:
    principal = store.principal
    if principal is None or principal.role != "admin":
        raise AuthorizationError(
            "credential management requires an authenticated admin",
            code="authorization_denied",
        )
    return principal


def add_credential(store: Store, actor: str, role: str, secret: str | None) -> dict[str, object]:
    """An admin adds an actor credential with a chosen role."""
    admin = require_admin(store)
    clean_actor = validation.require_actor(actor)
    clean_role = validation.require_choice(role, "role", ROLES)
    clean_secret = _require_secret(secret, env_var=NEW_SECRET_ENV_VAR)
    existing = store.conn.execute(
        "SELECT actor FROM actor_credentials WHERE actor = ?", (clean_actor,)
    ).fetchone()
    if existing is not None:
        raise ConflictError(f"actor {clean_actor} already has a credential", code="duplicate_actor")
    return _insert_credential(store, clean_actor, clean_role, clean_secret, audit_actor=admin.actor)


def list_credentials(conn: sqlite3.Connection) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT actor, role, enabled, created_at, updated_at, last_used_at "
        "FROM actor_credentials ORDER BY actor"
    ).fetchall()
    return [
        {
            "actor": row["actor"],
            "role": row["role"],
            "enabled": bool(row["enabled"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "last_used_at": row["last_used_at"],
        }
        for row in rows
    ]


def set_enabled(store: Store, actor: str, *, enabled: bool) -> dict[str, object]:
    """An admin enables or disables a credential (never the last admin)."""
    admin = require_admin(store)
    clean_actor = validation.require_actor(actor)
    with store.write_transaction():
        row = store.conn.execute(
            "SELECT role, enabled FROM actor_credentials WHERE actor = ?", (clean_actor,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"no credential for actor {clean_actor}", code="actor_not_found")
        if not enabled and row["role"] == "admin" and row["enabled"]:
            others = store.conn.execute(
                "SELECT COUNT(*) AS n FROM actor_credentials "
                "WHERE role = 'admin' AND enabled = 1 AND actor != ?",
                (clean_actor,),
            ).fetchone()
            if int(others["n"]) == 0:
                raise ConflictError("the last enabled admin cannot be disabled", code="last_admin")
        store.execute_audited(
            admin.actor,
            "enable" if enabled else "disable",
            "actor_credential",
            None,
            "UPDATE actor_credentials SET enabled = ?, updated_at = ? WHERE actor = ?",
            (1 if enabled else 0, timeutil.now_stamp(), clean_actor),
            {"actor": clean_actor},
        )
    _VERIFIED.clear()
    return {"actor": clean_actor, "enabled": enabled}


def rotate_secret(store: Store, actor: str, new_secret: str | None) -> dict[str, object]:
    """Rotate a secret: your own, or anyone's as admin."""
    principal = store.principal
    clean_actor = validation.require_actor(actor)
    if principal is None or (principal.actor != clean_actor and principal.role != "admin"):
        raise AuthorizationError(
            "secret rotation requires the actor themselves or an admin",
            code="authorization_denied",
        )
    clean_secret = _require_secret(new_secret, env_var=NEW_SECRET_ENV_VAR)
    salt = os.urandom(_SALT_BYTES)
    with store.write_transaction():
        cursor = store.conn.execute(
            "UPDATE actor_credentials SET salt = ?, secret_hash = ?, iterations = ?, "
            "updated_at = ? WHERE actor = ?",
            (
                salt,
                _hash_secret(clean_secret, salt, PBKDF2_ITERATIONS),
                PBKDF2_ITERATIONS,
                timeutil.now_stamp(),
                clean_actor,
            ),
        )
        if cursor.rowcount == 0:
            raise NotFoundError(f"no credential for actor {clean_actor}", code="actor_not_found")
        store.audit(principal.actor, "rotate", "actor_credential", None, {"actor": clean_actor})
    _VERIFIED.clear()
    return {"actor": clean_actor, "rotated": True}


def authenticate(store: Store, actor: str | None, secret: str | None) -> Principal | None:
    """Verify actor + secret against the store's credential table."""
    return authenticate_conn(store.conn, actor, secret, db_identity=str(store.db_path))


def authenticate_conn(
    conn: sqlite3.Connection,
    actor: str | None,
    secret: str | None,
    *,
    db_identity: str = "",
) -> Principal | None:
    """Verify actor + secret against a credential table.

    Returns None in bootstrap mode (no credentials yet) or when no
    secret was supplied (reads stay open; the write gate refuses).
    A wrong secret, unknown actor, or disabled credential refuses.
    """
    if credential_count(conn) == 0:
        return None
    if actor is None:
        return None
    clean_actor = validation.require_actor(actor)
    row = conn.execute(
        "SELECT role, salt, secret_hash, iterations, enabled, updated_at "
        "FROM actor_credentials WHERE actor = ?",
        (clean_actor,),
    ).fetchone()
    if row is None or not row["enabled"]:
        raise AuthorizationError(
            f"actor {clean_actor} is not an enabled credential",
            code="authentication_failed",
        )
    if not secret:
        # Reads stay open; the store write gate refuses mutations
        # for an unauthenticated principal.
        return None
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    cache_key = (db_identity, clean_actor, digest, str(row["updated_at"]))
    if cache_key not in _VERIFIED:
        candidate = _hash_secret(secret, bytes(row["salt"]), int(row["iterations"]))
        if not hmac.compare_digest(candidate, bytes(row["secret_hash"])):
            raise AuthorizationError(
                f"secret does not match actor {clean_actor}",
                code="authentication_failed",
            )
        _VERIFIED.add(cache_key)
    return Principal(clean_actor, str(row["role"]))


def prepare(store: Store, actor: str | None, secret: str | None) -> None:
    """Arm the store for one CLI command: authenticate, then enforce."""
    store.auth_enforced = True
    store.principal = authenticate(store, actor, secret)


def whoami(store: Store) -> dict[str, object]:
    principal = store.principal
    if principal is None:
        return {
            "authenticated": False,
            "bootstrap_open": credential_count(store.conn) == 0,
            "actor": None,
            "role": None,
        }
    return {
        "authenticated": True,
        "bootstrap_open": False,
        "actor": principal.actor,
        "role": principal.role,
    }


def _readonly_conn(path: Path) -> sqlite3.Connection:
    """A read-only connection to a database file, rows as mappings."""
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _has_credentials_table(conn: sqlite3.Connection) -> bool:
    table = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'actor_credentials'"
    ).fetchone()
    return table is not None


def _credentialled_admin(path: Path, actor: str | None, secret: str | None) -> Principal | None:
    """Admin principal for a credentialled database file, else None.

    Returns None when the file is missing, unreadable, or holds no
    credentials; raises only via authenticate_conn on bad secrets.
    """
    if not path.exists():
        return None
    conn = _readonly_conn(path)
    try:
        if not _has_credentials_table(conn) or credential_count(conn) == 0:
            return None
        return authenticate_conn(conn, actor, secret, db_identity=str(path))
    except sqlite3.Error:
        return None  # restore_database reports the corrupt backup
    finally:
        conn.close()


def authorize_restore(
    source: Path, actor: str | None, secret: str | None, *, current: Path | None = None
) -> None:
    """Restore never silently reverts to a credential-free database.

    A credentialled backup requires its own admin. A pre-auth backup
    restored over a credentialled live database requires the live
    database's admin, so --force alone cannot wipe credentials and
    reopen bootstrap. Only when neither side has credentials (a
    fresh install) does restore proceed under --force alone.
    """
    if not source.exists():
        return  # restore_database reports backup_not_found
    for path, label in ((source, "backup"), (current, "live database")):
        if path is None:
            continue
        principal = _credentialled_admin(path, actor, secret)
        if principal is None:
            # Distinguish "no credentials here" from "not authenticated":
            # _credentialled_admin returns None for both, so re-check
            # whether this side is credentialled at all.
            if _is_credentialled(path):
                raise AuthorizationError(
                    f"restoring requires --actor with {SECRET_ENV_VAR} set "
                    f"to the {label}'s admin secret",
                    code="authentication_required",
                )
            continue
        if principal.role != "admin":
            raise AuthorizationError(
                f"restoring requires an admin of the {label}",
                code="authorization_denied",
            )
        return


def _is_credentialled(path: Path) -> bool:
    if not path.exists():
        return False
    conn = _readonly_conn(path)
    try:
        return _has_credentials_table(conn) and credential_count(conn) > 0
    except sqlite3.Error:
        return False
    finally:
        conn.close()
