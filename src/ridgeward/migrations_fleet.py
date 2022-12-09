"""Vehicle and groomer fleet workshop schema.

Migration 39 adds the workshop layer over the existing vehicle
register: recurring service schedules with hour and kilometre
intervals and the completions that advance their baselines, work
orders with exact-cent part lines and exact-minute labour lines,
daily inspections with one row per checked item and its defect
severity, tyre and track wear measurements in tenths of a
millimetre, operator licences per vehicle kind, and timed
operator assignments. Fuel logs gain the engine-hour reading at
fill time so consumption per hour is derivable beside the
odometer. Append-only like every era: a schema change is a new
entry, never an edit to a released migration.
"""

from __future__ import annotations

FLEET_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        39,
        """
        ALTER TABLE fuel_logs ADD COLUMN engine_hours INTEGER;
        CREATE TABLE fleet_service_schedules (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
        kind TEXT NOT NULL,
        interval_hours INTEGER, interval_km INTEGER,
        last_hours INTEGER NOT NULL DEFAULT 0,
        last_km INTEGER NOT NULL DEFAULT 0, last_on TEXT,
        status TEXT NOT NULL DEFAULT 'active',
        notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_fleet_service_vehicle
        ON fleet_service_schedules(vehicle_id, status, kind);
        CREATE TABLE fleet_service_completions (
        id INTEGER PRIMARY KEY,
        schedule_id INTEGER NOT NULL REFERENCES fleet_service_schedules(id),
        vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
        done_on TEXT NOT NULL, engine_hours INTEGER NOT NULL,
        odometer_km INTEGER NOT NULL, cost_cents INTEGER NOT NULL,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
        );
        CREATE INDEX idx_fleet_completions_vehicle
        ON fleet_service_completions(vehicle_id, done_on);
        CREATE TABLE fleet_work_orders (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
        fault TEXT NOT NULL, priority TEXT NOT NULL DEFAULT 'normal',
        status TEXT NOT NULL DEFAULT 'open', opened_on TEXT NOT NULL,
        closed_on TEXT, resolution TEXT NOT NULL DEFAULT '',
        none_parts INTEGER NOT NULL DEFAULT 0,
        none_labour INTEGER NOT NULL DEFAULT 0,
        notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_fleet_work_vehicle
        ON fleet_work_orders(vehicle_id, status, priority);
        CREATE TABLE fleet_work_parts (
        id INTEGER PRIMARY KEY,
        work_id INTEGER NOT NULL REFERENCES fleet_work_orders(id),
        name TEXT NOT NULL, quantity INTEGER NOT NULL,
        unit_cents INTEGER NOT NULL, total_cents INTEGER NOT NULL,
        created_at TEXT NOT NULL
        );
        CREATE INDEX idx_fleet_parts_work ON fleet_work_parts(work_id);
        CREATE TABLE fleet_work_labour (
        id INTEGER PRIMARY KEY,
        work_id INTEGER NOT NULL REFERENCES fleet_work_orders(id),
        member_id INTEGER REFERENCES members(id),
        mechanic TEXT NOT NULL DEFAULT '', minutes INTEGER NOT NULL,
        rate_cents_per_hour INTEGER NOT NULL,
        total_cents INTEGER NOT NULL, worked_on TEXT NOT NULL,
        created_at TEXT NOT NULL
        );
        CREATE INDEX idx_fleet_labour_work ON fleet_work_labour(work_id);
        CREATE TABLE fleet_inspections (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
        inspector_member_id INTEGER NOT NULL REFERENCES members(id),
        inspected_on TEXT NOT NULL, odometer_km INTEGER NOT NULL,
        engine_hours INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'open', result TEXT,
        notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_fleet_inspections_vehicle
        ON fleet_inspections(vehicle_id, status, inspected_on);
        CREATE TABLE fleet_inspection_items (
        id INTEGER PRIMARY KEY,
        inspection_id INTEGER NOT NULL REFERENCES fleet_inspections(id),
        item TEXT NOT NULL, result TEXT NOT NULL,
        severity TEXT NOT NULL DEFAULT 'none',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        UNIQUE(inspection_id, item)
        );
        CREATE INDEX idx_fleet_items_inspection
        ON fleet_inspection_items(inspection_id, severity);
        CREATE TABLE fleet_wear_measurements (
        id INTEGER PRIMARY KEY,
        vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
        component TEXT NOT NULL, position TEXT NOT NULL,
        measured_on TEXT NOT NULL,
        remaining_tenths_mm INTEGER NOT NULL,
        limit_tenths_mm INTEGER NOT NULL,
        odometer_km INTEGER NOT NULL, engine_hours INTEGER NOT NULL,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
        );
        CREATE INDEX idx_fleet_wear_vehicle
        ON fleet_wear_measurements(vehicle_id, component, measured_on);
        CREATE TABLE fleet_licences (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        member_id INTEGER NOT NULL REFERENCES members(id),
        vehicle_kind TEXT NOT NULL, licence_number TEXT NOT NULL,
        issued_on TEXT NOT NULL, expires_on TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'active',
        notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_fleet_licences_member
        ON fleet_licences(member_id, vehicle_kind, status);
        CREATE TABLE fleet_operator_assignments (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
        member_id INTEGER NOT NULL REFERENCES members(id),
        starts_at TEXT NOT NULL, ends_at TEXT NOT NULL,
        purpose TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'assigned',
        notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_fleet_assign_vehicle
        ON fleet_operator_assignments(vehicle_id, status, starts_at);
        CREATE INDEX idx_fleet_assign_member
        ON fleet_operator_assignments(member_id, status, starts_at);
        """,
    ),
)
