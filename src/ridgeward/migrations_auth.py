"""Actor credential schema.

Migration 29 adds actor credentials: one row per actor who may
authenticate to the CLI, with a salted PBKDF2-HMAC-SHA256 secret
hash (never the secret), a role (admin, operator, viewer), and an
enabled flag. Bootstrap creates the first admin; after that every
mutation requires an authenticated actor whose role allows it.
"""

from __future__ import annotations

AUTH_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        29,
        """
        CREATE TABLE actor_credentials (
            actor TEXT PRIMARY KEY,
            role TEXT NOT NULL,
            salt BLOB NOT NULL,
            secret_hash BLOB NOT NULL,
            iterations INTEGER NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            last_used_at TEXT
        );
        CREATE INDEX idx_actor_credentials_role
            ON actor_credentials(role, enabled);
        """,
    ),
)
