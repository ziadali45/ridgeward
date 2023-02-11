"""Weddings and banquets schema.

Migration 42 adds event spaces with an exact guest capacity
per layout and an exact-cent rental, packages with an
exact-cent per-head price, a minimum guest count, and their
inclusions, member-linked coordinators with specialties,
bookings snapshotting rental, per-head price, and minimum
guests with the exact package, menu, and total cents that
settle them, payments against the deposit schedule, per-head
menu upgrade lines, menu tastings, vendor coordination rows,
timeline milestones, and one staffing plan per booking.
Append-only like every era: a schema change is a new entry,
never an edit to a released migration.
"""

from __future__ import annotations

BANQUET_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        42,
        """
        CREATE TABLE banquet_spaces (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
        kind TEXT NOT NULL, seated_capacity INTEGER NOT NULL,
        standing_capacity INTEGER NOT NULL, theatre_capacity INTEGER NOT NULL,
        cabaret_capacity INTEGER NOT NULL, rental_cents INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'closed', status_reason TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_banquet_spaces_kind_status ON banquet_spaces(kind, status);
        CREATE TABLE banquet_packages (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
        kind TEXT NOT NULL, per_head_cents INTEGER NOT NULL,
        minimum_guests INTEGER NOT NULL, inclusions TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'active', notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_banquet_packages_kind_status ON banquet_packages(kind, status);
        CREATE TABLE banquet_coordinators (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        member_id INTEGER NOT NULL UNIQUE REFERENCES members(id),
        specialties TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'active', notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_banquet_coordinators_status ON banquet_coordinators(status);
        CREATE TABLE banquet_bookings (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        space_id INTEGER NOT NULL REFERENCES banquet_spaces(id),
        package_id INTEGER NOT NULL REFERENCES banquet_packages(id),
        coordinator_id INTEGER REFERENCES banquet_coordinators(id),
        kind TEXT NOT NULL, client_name TEXT NOT NULL,
        contact TEXT NOT NULL DEFAULT '', layout TEXT NOT NULL,
        guests INTEGER NOT NULL, minimum_guests INTEGER NOT NULL,
        starts_at TEXT NOT NULL, ends_at TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'enquiry', status_reason TEXT NOT NULL DEFAULT '',
        rental_cents INTEGER NOT NULL, per_head_cents INTEGER NOT NULL,
        package_cents INTEGER NOT NULL, menu_cents INTEGER NOT NULL DEFAULT 0,
        total_cents INTEGER NOT NULL,
        cancellation_fee_cents INTEGER NOT NULL DEFAULT 0,
        refund_cents INTEGER NOT NULL DEFAULT 0,
        invoice_status TEXT NOT NULL DEFAULT 'open', invoice_settled_at TEXT,
        settled_at TEXT, notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_banquet_bookings_space_window
        ON banquet_bookings(space_id, status, starts_at, ends_at);
        CREATE INDEX idx_banquet_bookings_coordinator_window
        ON banquet_bookings(coordinator_id, status, starts_at, ends_at);
        CREATE INDEX idx_banquet_bookings_client ON banquet_bookings(client_name, status);
        CREATE INDEX idx_banquet_bookings_starts ON banquet_bookings(starts_at, status);
        CREATE TABLE banquet_payments (
        id INTEGER PRIMARY KEY,
        booking_id INTEGER NOT NULL REFERENCES banquet_bookings(id),
        kind TEXT NOT NULL, method TEXT NOT NULL,
        amount_cents INTEGER NOT NULL, paid_on TEXT NOT NULL,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_banquet_payments_booking ON banquet_payments(booking_id, paid_on);
        CREATE INDEX idx_banquet_payments_paid_on ON banquet_payments(paid_on, kind);
        CREATE TABLE banquet_menu_lines (
        id INTEGER PRIMARY KEY,
        booking_id INTEGER NOT NULL REFERENCES banquet_bookings(id),
        course TEXT NOT NULL, name TEXT NOT NULL,
        per_head_cents INTEGER NOT NULL, guests INTEGER NOT NULL,
        total_cents INTEGER NOT NULL,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_banquet_menu_booking ON banquet_menu_lines(booking_id, course);
        CREATE TABLE banquet_tastings (
        id INTEGER PRIMARY KEY,
        booking_id INTEGER NOT NULL REFERENCES banquet_bookings(id),
        scheduled_on TEXT NOT NULL, attendees INTEGER NOT NULL,
        fee_cents INTEGER NOT NULL, outcome TEXT NOT NULL DEFAULT 'pending',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_banquet_tastings_booking ON banquet_tastings(booking_id, scheduled_on);
        CREATE TABLE banquet_vendors (
        id INTEGER PRIMARY KEY,
        booking_id INTEGER NOT NULL REFERENCES banquet_bookings(id),
        kind TEXT NOT NULL, name TEXT NOT NULL, contact TEXT NOT NULL DEFAULT '',
        fee_cents INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'booked',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_banquet_vendors_booking ON banquet_vendors(booking_id, kind);
        CREATE TABLE banquet_milestones (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        booking_id INTEGER NOT NULL REFERENCES banquet_bookings(id),
        kind TEXT NOT NULL, title TEXT NOT NULL, due_on TEXT NOT NULL,
        completed_at TEXT, notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_banquet_milestones_booking ON banquet_milestones(booking_id, due_on);
        CREATE INDEX idx_banquet_milestones_due ON banquet_milestones(completed_at, due_on);
        CREATE TABLE banquet_staffing (
        id INTEGER PRIMARY KEY,
        booking_id INTEGER NOT NULL UNIQUE REFERENCES banquet_bookings(id),
        servers INTEGER NOT NULL DEFAULT 0, bartenders INTEGER NOT NULL DEFAULT 0,
        chefs INTEGER NOT NULL DEFAULT 0,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        """,
    ),
)
