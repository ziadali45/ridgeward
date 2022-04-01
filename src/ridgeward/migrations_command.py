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
    (
        17,
        """
        CREATE TABLE landing_zones (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            zone_id INTEGER REFERENCES zones(id),
            name TEXT NOT NULL,
            elevation_m INTEGER,
            surface TEXT NOT NULL DEFAULT 'snow',
            status TEXT NOT NULL DEFAULT 'active',
            max_weight_kg INTEGER NOT NULL DEFAULT 6000,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE flight_requests (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            incident_id INTEGER REFERENCES incidents(id),
            kind TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'normal',
            status TEXT NOT NULL DEFAULT 'requested',
            patient_count INTEGER NOT NULL DEFAULT 0,
            pickup_lz_id INTEGER REFERENCES landing_zones(id),
            dropoff_lz_id INTEGER REFERENCES landing_zones(id),
            aircraft_weight_kg INTEGER,
            wind_kph INTEGER,
            visibility_m INTEGER,
            ceiling_m INTEGER,
            decision_reason TEXT NOT NULL DEFAULT '',
            requested_at TEXT NOT NULL,
            launched_at TEXT,
            completed_at TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_flight_requests_status ON flight_requests(status, priority);
        CREATE TABLE flight_legs (
            id INTEGER PRIMARY KEY,
            request_id INTEGER NOT NULL REFERENCES flight_requests(id),
            kind TEXT NOT NULL,
            started_at TEXT NOT NULL,
            ended_at TEXT,
            load_kg INTEGER,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_flight_legs_request ON flight_legs(request_id, started_at);
        """,
    ),
    (
        18,
        """
        CREATE TABLE trailheads (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            zone_id INTEGER REFERENCES zones(id),
            name TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            capacity_parties INTEGER NOT NULL DEFAULT 20,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE backcountry_permits (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            trailhead_id INTEGER NOT NULL REFERENCES trailheads(id),
            leader_name TEXT NOT NULL,
            contact TEXT NOT NULL,
            party_size INTEGER NOT NULL,
            members_returned INTEGER NOT NULL DEFAULT 0,
            route TEXT NOT NULL,
            starts_on TEXT NOT NULL,
            expected_return_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'issued',
            vehicle_plate TEXT NOT NULL DEFAULT '',
            checked_in_at TEXT,
            returned_at TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_permits_trailhead ON backcountry_permits(trailhead_id, status);
        CREATE INDEX idx_permits_return ON backcountry_permits(status, expected_return_at);
        """,
    ),
)
