"""Actor verification: authentication, arming, and restore authority.

Credential management (bootstrap, add, list, enable, rotate) stays in
``auth``; this module proves a presented secret against the stored
salted hash, arms the store for one command, answers whoami, and
authorizes a database restore against the source database's own
credentials, read-only. The verified-principal cache is the shared
set in ``auth``, so disabling or rotating a credential clears it for
both sides. Fail closed throughout, as ``auth`` documents.
"""

from __future__ import annotations

import hashlib
import hmac
import sqlite3
from pathlib import Path

from ridgeward import validation
from ridgeward.auth_secrets import (
    _VERIFIED,
    SECRET_ENV_VAR,
    Principal,
    _hash_secret,
    credential_count,
)
from ridgeward.errors import AuthorizationError
from ridgeward.store import Store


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
