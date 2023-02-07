"""Lodging schema.

Migration 42 adds properties, room types (exact capacity and
base-rate cents), physical rooms (floor, feature set, earned
readiness status), rate seasons (inclusive date ranges at an
exact basis-point multiplier), reservations snapshotting the
nightly rates, room total, deposit due and paid, and the
cancellation, no-show, early, and late fee cents that settle
them, housekeeping tasks whose inspection earns a ready
room, and folio charge and payment lines in exact cents.
Append-only like every era: a schema change is a new entry,
never an edit to a released migration.
"""

from __future__ import annotations

LODGE_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        42,
        """
        CREATE TABLE lodge_properties (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
        kind TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open',
        status_reason TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_lodge_properties_kind_status ON lodge_properties(kind, status);
        CREATE TABLE lodge_room_types (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        property_id INTEGER NOT NULL REFERENCES lodge_properties(id),
        name TEXT NOT NULL, capacity INTEGER NOT NULL,
        base_rate_cents INTEGER NOT NULL, bed_kind TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'active', status_reason TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_lodge_room_types_property ON lodge_room_types(property_id, status);
        CREATE TABLE lodge_rooms (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        property_id INTEGER NOT NULL REFERENCES lodge_properties(id),
        room_type_id INTEGER NOT NULL REFERENCES lodge_room_types(id),
        floor INTEGER NOT NULL, features TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'dirty', status_reason TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_lodge_rooms_type_status ON lodge_rooms(room_type_id, status);
        CREATE INDEX idx_lodge_rooms_property_floor ON lodge_rooms(property_id, floor, code);
        CREATE TABLE lodge_rate_seasons (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        room_type_id INTEGER NOT NULL REFERENCES lodge_room_types(id),
        name TEXT NOT NULL, starts_on TEXT NOT NULL, ends_on TEXT NOT NULL,
        multiplier_bps INTEGER NOT NULL, notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_lodge_seasons_type_window
        ON lodge_rate_seasons(room_type_id, starts_on, ends_on);
        CREATE TABLE lodge_reservations (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        property_id INTEGER NOT NULL REFERENCES lodge_properties(id),
        room_type_id INTEGER NOT NULL REFERENCES lodge_room_types(id),
        room_id INTEGER REFERENCES lodge_rooms(id),
        guest_name TEXT NOT NULL, contact TEXT NOT NULL DEFAULT '',
        party_size INTEGER NOT NULL DEFAULT 1,
        check_in_on TEXT NOT NULL, check_out_on TEXT NOT NULL,
        nights INTEGER NOT NULL, base_rate_cents INTEGER NOT NULL,
        nightly_rates_cents TEXT NOT NULL, first_night_cents INTEGER NOT NULL,
        last_night_cents INTEGER NOT NULL, room_total_cents INTEGER NOT NULL,
        deposit_due_cents INTEGER NOT NULL, deposit_paid_cents INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'held', status_reason TEXT NOT NULL DEFAULT '',
        cancellation_fee_cents INTEGER NOT NULL DEFAULT 0,
        refund_cents INTEGER NOT NULL DEFAULT 0,
        early_fee_cents INTEGER NOT NULL DEFAULT 0,
        late_fee_cents INTEGER NOT NULL DEFAULT 0,
        checked_in_at TEXT, checked_out_at TEXT, settled_at TEXT,
        folio_status TEXT NOT NULL DEFAULT 'open',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_lodge_reservations_type_window
        ON lodge_reservations(room_type_id, status, check_in_on, check_out_on);
        CREATE INDEX idx_lodge_reservations_room_window
        ON lodge_reservations(room_id, status, check_in_on, check_out_on);
        CREATE INDEX idx_lodge_reservations_guest ON lodge_reservations(guest_name, status);
        CREATE INDEX idx_lodge_reservations_checkin ON lodge_reservations(check_in_on, status);
        CREATE TABLE lodge_housekeeping_tasks (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        room_id INTEGER NOT NULL REFERENCES lodge_rooms(id),
        reservation_id INTEGER REFERENCES lodge_reservations(id),
        kind TEXT NOT NULL, priority TEXT NOT NULL DEFAULT 'normal',
        status TEXT NOT NULL DEFAULT 'pending', status_reason TEXT NOT NULL DEFAULT '',
        assigned_to TEXT NOT NULL DEFAULT '', due_on TEXT NOT NULL,
        estimated_minutes INTEGER NOT NULL, actual_minutes INTEGER,
        inspection_attempts INTEGER NOT NULL DEFAULT 0,
        cleaned_at TEXT, inspected_at TEXT,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_lodge_hk_room_status ON lodge_housekeeping_tasks(room_id, status);
        CREATE INDEX idx_lodge_hk_due_status ON lodge_housekeeping_tasks(due_on, status);
        CREATE TABLE lodge_folio_charges (
        id INTEGER PRIMARY KEY,
        reservation_id INTEGER NOT NULL REFERENCES lodge_reservations(id),
        kind TEXT NOT NULL, description TEXT NOT NULL,
        quantity INTEGER NOT NULL, unit_cents INTEGER NOT NULL,
        total_cents INTEGER NOT NULL, notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_lodge_charges_reservation ON lodge_folio_charges(reservation_id, kind);
        CREATE TABLE lodge_folio_payments (
        id INTEGER PRIMARY KEY,
        reservation_id INTEGER NOT NULL REFERENCES lodge_reservations(id),
        purpose TEXT NOT NULL, method TEXT NOT NULL,
        amount_cents INTEGER NOT NULL, reference TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_lodge_payments_reservation
        ON lodge_folio_payments(reservation_id, purpose);
        """,
    ),
)
