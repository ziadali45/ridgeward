"""Command-era schema: incident command, helicopter operations, and
backcountry permits (migrations 16-18).

Append-only like every era: a schema change is a new entry, never an
edit to a released migration.
"""

from __future__ import annotations

COMMAND_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        16,
        """
        CREATE TABLE command_posts (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            incident_id INTEGER NOT NULL REFERENCES incidents(id),
            name TEXT NOT NULL,
            location TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'planned',
            established_at TEXT,
            demobilized_at TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_command_posts_incident ON command_posts(incident_id, status);
        CREATE TABLE command_roles (
            id INTEGER PRIMARY KEY,
            post_id INTEGER NOT NULL REFERENCES command_posts(id),
            role TEXT NOT NULL,
            member_id INTEGER REFERENCES members(id),
            agency TEXT NOT NULL DEFAULT '',
            assigned_at TEXT NOT NULL,
            relieved_at TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX idx_command_role_active
            ON command_roles(post_id, role) WHERE relieved_at IS NULL;
        CREATE INDEX idx_command_roles_post ON command_roles(post_id, relieved_at);
        CREATE TABLE operational_periods (
            id INTEGER PRIMARY KEY,
            post_id INTEGER NOT NULL REFERENCES command_posts(id),
            number INTEGER NOT NULL,
            starts_at TEXT NOT NULL,
            ends_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'planned',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (post_id, number)
        );
        CREATE TABLE period_objectives (
            id INTEGER PRIMARY KEY,
            period_id INTEGER NOT NULL REFERENCES operational_periods(id),
            text TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'normal',
            status TEXT NOT NULL DEFAULT 'open',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_objectives_period ON period_objectives(period_id, status);
        CREATE TABLE resource_orders (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            post_id INTEGER NOT NULL REFERENCES command_posts(id),
            kind TEXT NOT NULL,
            description TEXT NOT NULL,
            quantity INTEGER NOT NULL DEFAULT 1,
            priority TEXT NOT NULL DEFAULT 'normal',
            status TEXT NOT NULL DEFAULT 'requested',
            needed_by TEXT,
            filled_at TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_resource_orders_post ON resource_orders(post_id, status);
        """,
    ),
)
