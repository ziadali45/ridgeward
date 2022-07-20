"""Lift-operations schema.

Migration 29 adds the lift register, daily pre-operation checks with
their per-item results, defects, periodic inspections, operating
days, and wind holds. Append-only like every era: a schema change is
a new entry, never an edit to a released migration. The partial
unique indexes make "one open day per lift" and "one active hold per
day" database facts, not just application hopes.
"""

from __future__ import annotations

LIFTS_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        29,
        """
        CREATE TABLE lifts (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        zone_id INTEGER NOT NULL REFERENCES zones(id), name TEXT NOT NULL,
        kind TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'standby',
        capacity_per_hour INTEGER NOT NULL, length_m INTEGER NOT NULL,
        vertical_m INTEGER NOT NULL, carriers INTEGER NOT NULL,
        wind_limit_kmh INTEGER NOT NULL DEFAULT 60,
        installed_on TEXT NOT NULL,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_lifts_zone_status ON lifts(zone_id, status);
        CREATE TABLE lift_checks (
        id INTEGER PRIMARY KEY,
        lift_id INTEGER NOT NULL REFERENCES lifts(id),
        checker_id INTEGER NOT NULL REFERENCES members(id),
        checked_at TEXT NOT NULL, result TEXT NOT NULL,
        critical_failures INTEGER NOT NULL DEFAULT 0,
        failed_items INTEGER NOT NULL DEFAULT 0,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_lift_checks_lift_day
            ON lift_checks(lift_id, checked_at, id);
        CREATE TABLE lift_check_items (
        id INTEGER PRIMARY KEY,
        check_id INTEGER NOT NULL REFERENCES lift_checks(id),
        item TEXT NOT NULL, critical INTEGER NOT NULL DEFAULT 0,
        result TEXT NOT NULL,
        UNIQUE(check_id, item)
        );
        CREATE INDEX idx_lift_check_items_check ON lift_check_items(check_id);
        CREATE TABLE lift_defects (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        lift_id INTEGER NOT NULL REFERENCES lifts(id), title TEXT NOT NULL,
        severity TEXT NOT NULL DEFAULT 'normal',
        status TEXT NOT NULL DEFAULT 'open',
        reported_by_id INTEGER NOT NULL REFERENCES members(id),
        reported_at TEXT NOT NULL, resolved_at TEXT,
        resolution TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_lift_defects_lift ON lift_defects(lift_id, status, severity);
        CREATE TABLE lift_inspections (
        id INTEGER PRIMARY KEY,
        lift_id INTEGER NOT NULL REFERENCES lifts(id),
        inspector_id INTEGER NOT NULL REFERENCES members(id),
        kind TEXT NOT NULL, inspected_on TEXT NOT NULL,
        result TEXT NOT NULL, next_due_on TEXT NOT NULL,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_lift_inspections_lift
            ON lift_inspections(lift_id, inspected_on, id);
        CREATE TABLE lift_operations (
        id INTEGER PRIMARY KEY,
        lift_id INTEGER NOT NULL REFERENCES lifts(id),
        operator_id INTEGER NOT NULL REFERENCES members(id),
        opened_at TEXT NOT NULL, closed_at TEXT,
        status TEXT NOT NULL DEFAULT 'open',
        close_reason TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX idx_lift_operations_one_open
            ON lift_operations(lift_id) WHERE status = 'open';
        CREATE INDEX idx_lift_operations_day
            ON lift_operations(lift_id, opened_at);
        CREATE TABLE lift_holds (
        id INTEGER PRIMARY KEY,
        operation_id INTEGER NOT NULL REFERENCES lift_operations(id),
        lift_id INTEGER NOT NULL REFERENCES lifts(id),
        started_at TEXT NOT NULL, ended_at TEXT,
        wind_kmh INTEGER, reason TEXT NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX idx_lift_holds_one_active
            ON lift_holds(operation_id) WHERE ended_at IS NULL;
        CREATE INDEX idx_lift_holds_lift_day ON lift_holds(lift_id, started_at);
        """,
    ),
)
