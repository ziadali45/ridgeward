"""Actor secret primitives: sourcing, hashing, verification cache.

A secret arrives only through the environment or an
interactive prompt -- never argv, never logged, never stored.
What is stored is a salted PBKDF2-HMAC-SHA256 hash; what is
cached for the process is only a digest of a verified secret.
Credential management itself (bootstrap, add, enable, rotate)
stays in ``auth``, which re-exports these names.
"""

import getpass
import hashlib
import os
import sqlite3
import sys
from dataclasses import dataclass

from ridgeward.errors import AuthorizationError, ValidationError

SECRET_ENV_VAR = "RIDGEWARD_ACTOR_SECRET"
NEW_SECRET_ENV_VAR = "RIDGEWARD_ACTOR_SECRET_NEW"
MIN_SECRET_LENGTH = 12
PBKDF2_ITERATIONS = 600_000
_SALT_BYTES = 16

# Verified (database, actor, secret digest, credential updated_at) for
# this process, so a long-lived embedding does not re-run PBKDF2 on
# every command. The secret itself is never kept, only its digest.
# The cache is bounded: at the limit it clears wholesale rather than
# growing without bound in a long-lived embedding; the next command
# simply re-verifies through PBKDF2.
_VERIFIED: set[tuple[str, str, bytes, str]] = set()
VERIFIED_CACHE_LIMIT = 256


def remember_verified(key: tuple[str, str, bytes, str]) -> None:
    """Cache one verified principal, clearing the cache at its limit."""
    if len(_VERIFIED) >= VERIFIED_CACHE_LIMIT:
        _VERIFIED.clear()
    _VERIFIED.add(key)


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
