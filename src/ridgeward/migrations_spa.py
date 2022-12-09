"""Spa and wellness centre schema.

Migration 40 adds treatment rooms (zone, kind, capacity, status),
treatments (exact duration minutes, exact-cent price, the
therapist qualification required, and the contraindications a
guest must not attest), therapists linked to members with their
qualifications and turnaround buffer, therapist shift windows,
session packages with exact sessions bought, used, and expiry,
bookings snapshotting duration, buffer, and price with the exact
gross, discount, add-on, total, fee, and refund cents that settle
them, retail add-on lines on a booking, and pool water quality
checks in exact chlorine and pH tenths. Append-only like every
era: a schema change is a new entry, never an edit to a released
migration.
"""

from __future__ import annotations

SPA_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        40,
        """
        CREATE TABLE spa_rooms (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
        zone TEXT NOT NULL, kind TEXT NOT NULL, capacity INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'closed', status_reason TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_spa_rooms_kind_status ON spa_rooms(kind, status);
        CREATE INDEX idx_spa_rooms_zone_status ON spa_rooms(zone, status);
        CREATE TABLE spa_treatments (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
        kind TEXT NOT NULL, duration_minutes INTEGER NOT NULL,
        price_cents INTEGER NOT NULL, qualification TEXT NOT NULL,
        contraindications TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'active', notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_spa_treatments_kind_status ON spa_treatments(kind, status);
        CREATE TABLE spa_therapists (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        member_id INTEGER NOT NULL UNIQUE REFERENCES members(id),
        qualifications TEXT NOT NULL DEFAULT '',
        turnaround_minutes INTEGER NOT NULL DEFAULT 15,
        status TEXT NOT NULL DEFAULT 'active', notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_spa_therapists_status ON spa_therapists(status);
        CREATE TABLE spa_shifts (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        therapist_id INTEGER NOT NULL REFERENCES spa_therapists(id),
        starts_at TEXT NOT NULL, ends_at TEXT NOT NULL,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_spa_shifts_therapist_window
        ON spa_shifts(therapist_id, starts_at, ends_at);
        CREATE TABLE spa_packages (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, guest_name TEXT NOT NULL,
        treatment_id INTEGER REFERENCES spa_treatments(id),
        sessions_total INTEGER NOT NULL, sessions_used INTEGER NOT NULL DEFAULT 0,
        price_cents INTEGER NOT NULL, purchased_on TEXT NOT NULL,
        expires_on TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active',
        status_reason TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_spa_packages_guest_status ON spa_packages(guest_name, status);
        CREATE INDEX idx_spa_packages_expiry ON spa_packages(status, expires_on);
        CREATE TABLE spa_bookings (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        treatment_id INTEGER NOT NULL REFERENCES spa_treatments(id),
        room_id INTEGER NOT NULL REFERENCES spa_rooms(id),
        therapist_id INTEGER NOT NULL REFERENCES spa_therapists(id),
        package_id INTEGER REFERENCES spa_packages(id),
        guest_name TEXT NOT NULL, party_size INTEGER NOT NULL DEFAULT 1,
        guest_conditions TEXT NOT NULL DEFAULT '',
        starts_at TEXT NOT NULL, ends_at TEXT NOT NULL,
        duration_minutes INTEGER NOT NULL, turnaround_minutes INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'booked', status_reason TEXT NOT NULL DEFAULT '',
        unit_price_cents INTEGER NOT NULL, gross_cents INTEGER NOT NULL,
        discount_kind TEXT NOT NULL DEFAULT 'none',
        discount_cents INTEGER NOT NULL DEFAULT 0,
        addons_cents INTEGER NOT NULL DEFAULT 0, total_cents INTEGER NOT NULL,
        cancellation_fee_cents INTEGER NOT NULL DEFAULT 0,
        refund_cents INTEGER NOT NULL DEFAULT 0,
        package_session_returned INTEGER NOT NULL DEFAULT 0,
        contact TEXT NOT NULL DEFAULT '', settled_at TEXT,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_spa_bookings_therapist_window
        ON spa_bookings(therapist_id, status, starts_at, ends_at);
        CREATE INDEX idx_spa_bookings_room_window
        ON spa_bookings(room_id, status, starts_at, ends_at);
        CREATE INDEX idx_spa_bookings_guest ON spa_bookings(guest_name, status);
        CREATE INDEX idx_spa_bookings_starts ON spa_bookings(starts_at, status);
        CREATE TABLE spa_booking_addons (
        id INTEGER PRIMARY KEY,
        booking_id INTEGER NOT NULL REFERENCES spa_bookings(id),
        name TEXT NOT NULL, kind TEXT NOT NULL, quantity INTEGER NOT NULL,
        unit_price_cents INTEGER NOT NULL, total_cents INTEGER NOT NULL,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_spa_addons_booking ON spa_booking_addons(booking_id, kind);
        CREATE TABLE spa_water_checks (
        id INTEGER PRIMARY KEY,
        room_id INTEGER NOT NULL REFERENCES spa_rooms(id),
        checked_at TEXT NOT NULL, chlorine_x10 INTEGER NOT NULL,
        ph_x10 INTEGER NOT NULL, temperature_x10 INTEGER,
        in_range INTEGER NOT NULL, notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_spa_water_room_checked ON spa_water_checks(room_id, checked_at);
        CREATE INDEX idx_spa_water_range_checked ON spa_water_checks(in_range, checked_at);
        """,
    ),
)
