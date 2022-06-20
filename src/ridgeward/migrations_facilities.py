"""Facilities schema: buildings, systems, work orders, inspections.

Migration 26 adds base facilities and work orders. A building system's
last service and next due date are derived from its passing service
records (falling back to the install date), never stored, so the
schedule cannot drift from the evidence. Work-order cost variance is
likewise derived from estimated and actual cents at read time.
Append-only like every era: a schema change is a new entry.
"""

from __future__ import annotations

FACILITIES_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        26,
        """
        CREATE TABLE facilities (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            zone_id INTEGER REFERENCES zones(id),
            status TEXT NOT NULL DEFAULT 'open',
            status_reason TEXT NOT NULL DEFAULT '',
            capacity INTEGER NOT NULL DEFAULT 0,
            opened_on TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_facilities_status ON facilities(status, kind);
        CREATE INDEX idx_facilities_zone ON facilities(zone_id, code);
        CREATE TABLE building_systems (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            facility_id INTEGER NOT NULL REFERENCES facilities(id),
            kind TEXT NOT NULL,
            installed_on TEXT NOT NULL,
            service_interval_days INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'operational',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_systems_facility ON building_systems(facility_id, kind);
        CREATE INDEX idx_systems_status ON building_systems(status, kind);
        CREATE TABLE contractors (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            trade TEXT NOT NULL,
            email TEXT NOT NULL DEFAULT '',
            phone TEXT NOT NULL DEFAULT '',
            insurance_expires_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_contractors_status
            ON contractors(status, insurance_expires_on);
        CREATE TABLE system_services (
            id INTEGER PRIMARY KEY,
            system_id INTEGER NOT NULL REFERENCES building_systems(id),
            member_id INTEGER REFERENCES members(id),
            contractor_id INTEGER REFERENCES contractors(id),
            on_date TEXT NOT NULL,
            result TEXT NOT NULL,
            cost_cents INTEGER NOT NULL DEFAULT 0,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_services_system_date
            ON system_services(system_id, on_date);
        CREATE INDEX idx_services_date ON system_services(on_date, result);
        CREATE TABLE work_orders (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            facility_id INTEGER NOT NULL REFERENCES facilities(id),
            title TEXT NOT NULL,
            category TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'normal',
            status TEXT NOT NULL DEFAULT 'open',
            requested_by_id INTEGER NOT NULL REFERENCES members(id),
            assigned_member_id INTEGER REFERENCES members(id),
            contractor_id INTEGER REFERENCES contractors(id),
            opened_on TEXT NOT NULL,
            due_on TEXT NOT NULL,
            estimated_cost_cents INTEGER NOT NULL DEFAULT 0,
            actual_cost_cents INTEGER,
            blocked_reason TEXT NOT NULL DEFAULT '',
            completion_note TEXT NOT NULL DEFAULT '',
            completed_on TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_work_facility_status
            ON work_orders(facility_id, status, priority);
        CREATE INDEX idx_work_status_due ON work_orders(status, due_on);
        CREATE INDEX idx_work_contractor ON work_orders(contractor_id, status);
        CREATE INDEX idx_work_completed ON work_orders(completed_on, category);
        CREATE TABLE facility_inspections (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            facility_id INTEGER NOT NULL REFERENCES facilities(id),
            inspector_id INTEGER NOT NULL REFERENCES members(id),
            on_date TEXT NOT NULL,
            kind TEXT NOT NULL,
            result TEXT NOT NULL,
            findings_count INTEGER NOT NULL DEFAULT 0,
            next_due_on TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_inspections_facility
            ON facility_inspections(facility_id, kind, on_date);
        CREATE INDEX idx_inspections_due
            ON facility_inspections(next_due_on, result);
        """,
    ),
)
