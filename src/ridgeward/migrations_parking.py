"""Parking and shuttle transport schema.

Migration 36 adds parking lots in zones (capacity with EV and
accessible subsets, exact-cent hourly, overstay, and lost-ticket
rates, grace and max-stay minutes), permits bound to a plate and
optionally one lot (validity window, exact-cent price, pro-rata
refund), entry scans that carry their exit charges once the vehicle
leaves, shuttle routes with sequenced stops and headway schedules,
driver-linked runs with passenger counts and signed delay, and lot
incidents whose tow outcome can close the matching entry. Occupancy
and permit activity are derived from these rows, never stored.
Append-only like every era: a schema change is a new entry, never
an edit to a released migration.
"""

from __future__ import annotations

PARKING_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        36,
        """
        CREATE TABLE parking_lots (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
        zone_id INTEGER NOT NULL REFERENCES zones(id),
        capacity INTEGER NOT NULL, ev_spaces INTEGER NOT NULL DEFAULT 0,
        accessible_spaces INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'open',
        hourly_cents INTEGER NOT NULL DEFAULT 0,
        overstay_cents_per_hour INTEGER NOT NULL DEFAULT 0,
        lost_ticket_fee_cents INTEGER NOT NULL DEFAULT 0,
        grace_minutes INTEGER NOT NULL DEFAULT 0,
        max_stay_minutes INTEGER NOT NULL DEFAULT 0,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_parking_lots_zone_status ON parking_lots(zone_id, status);
        CREATE TABLE parking_permits (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, kind TEXT NOT NULL,
        plate TEXT NOT NULL, holder_name TEXT NOT NULL,
        lot_id INTEGER REFERENCES parking_lots(id),
        valid_from TEXT NOT NULL, valid_until TEXT NOT NULL,
        price_cents INTEGER NOT NULL, sold_on TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'active',
        refund_cents INTEGER NOT NULL DEFAULT 0, refunded_on TEXT,
        refund_reason TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_parking_permits_plate_window
        ON parking_permits(plate, status, valid_from, valid_until);
        CREATE INDEX idx_parking_permits_lot_sold ON parking_permits(lot_id, sold_on);
        CREATE TABLE parking_entries (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        lot_id INTEGER NOT NULL REFERENCES parking_lots(id),
        permit_id INTEGER REFERENCES parking_permits(id),
        plate TEXT NOT NULL, space_kind TEXT NOT NULL DEFAULT 'standard',
        status TEXT NOT NULL DEFAULT 'inside',
        entered_at TEXT NOT NULL, exited_at TEXT,
        duration_minutes INTEGER NOT NULL DEFAULT 0,
        base_cents INTEGER NOT NULL DEFAULT 0,
        overstay_minutes INTEGER NOT NULL DEFAULT 0,
        overstay_hours INTEGER NOT NULL DEFAULT 0,
        overstay_cents INTEGER NOT NULL DEFAULT 0,
        lost_ticket INTEGER NOT NULL DEFAULT 0,
        lost_ticket_cents INTEGER NOT NULL DEFAULT 0,
        fee_cents INTEGER NOT NULL DEFAULT 0,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_parking_entries_lot_status ON parking_entries(lot_id, status);
        CREATE INDEX idx_parking_entries_plate_status ON parking_entries(plate, status);
        CREATE INDEX idx_parking_entries_exited ON parking_entries(exited_at);
        CREATE TABLE shuttle_routes (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
        origin TEXT NOT NULL, destination TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'active',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_shuttle_routes_status ON shuttle_routes(status, code);
        CREATE TABLE shuttle_stops (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        route_id INTEGER NOT NULL REFERENCES shuttle_routes(id),
        lot_id INTEGER REFERENCES parking_lots(id),
        name TEXT NOT NULL, sequence INTEGER NOT NULL,
        minute_offset INTEGER NOT NULL DEFAULT 0,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_shuttle_stops_route_seq ON shuttle_stops(route_id, sequence);
        CREATE TABLE shuttle_schedules (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        route_id INTEGER NOT NULL REFERENCES shuttle_routes(id),
        day_kind TEXT NOT NULL, first_minute INTEGER NOT NULL,
        last_minute INTEGER NOT NULL, headway_minutes INTEGER NOT NULL,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_shuttle_schedules_route_day ON shuttle_schedules(route_id, day_kind);
        CREATE TABLE shuttle_runs (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        route_id INTEGER NOT NULL REFERENCES shuttle_routes(id),
        driver_member_id INTEGER NOT NULL REFERENCES members(id),
        vehicle_code TEXT NOT NULL,
        scheduled_start TEXT NOT NULL, scheduled_end TEXT NOT NULL,
        actual_start TEXT, actual_end TEXT,
        status TEXT NOT NULL DEFAULT 'scheduled',
        seats INTEGER NOT NULL, boarded INTEGER NOT NULL DEFAULT 0,
        alighted INTEGER NOT NULL DEFAULT 0,
        delay_minutes INTEGER NOT NULL DEFAULT 0,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_shuttle_runs_route_start ON shuttle_runs(route_id, scheduled_start);
        CREATE INDEX idx_shuttle_runs_driver_window
        ON shuttle_runs(driver_member_id, scheduled_start, scheduled_end);
        CREATE INDEX idx_shuttle_runs_vehicle_window
        ON shuttle_runs(vehicle_code, scheduled_start, scheduled_end);
        CREATE TABLE parking_incidents (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        lot_id INTEGER NOT NULL REFERENCES parking_lots(id),
        entry_id INTEGER REFERENCES parking_entries(id),
        plate TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL,
        severity TEXT NOT NULL DEFAULT 'minor',
        status TEXT NOT NULL DEFAULT 'open',
        occurred_at TEXT NOT NULL, description TEXT NOT NULL,
        tow_company TEXT NOT NULL DEFAULT '',
        tow_fee_cents INTEGER NOT NULL DEFAULT 0,
        resolved_at TEXT, resolution TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_parking_incidents_lot_status ON parking_incidents(lot_id, status);
        CREATE INDEX idx_parking_incidents_occurred ON parking_incidents(occurred_at);
        """,
    ),
)
