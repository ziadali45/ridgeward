"""Ski school and rental schema.

Migration 32 adds instructors (member-linked, with certification,
languages, and disciplines), lesson products, bookings with their
student rosters and exact-cent cancellation outcome, the rental
fleet, rentals (booking-linked or walk-in), and damage reports.
Append-only like every era: a schema change is a new entry, never an
edit to a released migration.
"""

from __future__ import annotations

SCHOOL_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        32,
        """
        CREATE TABLE school_instructors (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        member_id INTEGER NOT NULL UNIQUE REFERENCES members(id),
        cert_level TEXT NOT NULL, languages TEXT NOT NULL,
        disciplines TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_school_instructors_status
            ON school_instructors(status, cert_level);
        CREATE TABLE lesson_products (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL, kind TEXT NOT NULL, discipline TEXT NOT NULL,
        duration_minutes INTEGER NOT NULL, max_students INTEGER NOT NULL,
        price_cents INTEGER NOT NULL,
        cancel_fee_pct INTEGER NOT NULL DEFAULT 50,
        status TEXT NOT NULL DEFAULT 'active',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_lesson_products_kind
            ON lesson_products(status, kind, discipline);
        CREATE TABLE lesson_bookings (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        product_id INTEGER NOT NULL REFERENCES lesson_products(id),
        instructor_id INTEGER NOT NULL REFERENCES school_instructors(id),
        starts_at TEXT NOT NULL, ends_at TEXT NOT NULL,
        students_count INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'booked',
        price_cents INTEGER NOT NULL, total_cents INTEGER NOT NULL,
        cancel_fee_pct INTEGER NOT NULL,
        cancelled_at TEXT, cancel_fee_cents INTEGER, refund_cents INTEGER,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_lesson_bookings_instructor
            ON lesson_bookings(instructor_id, status, starts_at);
        CREATE INDEX idx_lesson_bookings_session
            ON lesson_bookings(product_id, instructor_id, starts_at, status);
        CREATE INDEX idx_lesson_bookings_day
            ON lesson_bookings(starts_at, status);
        CREATE TABLE lesson_students (
        id INTEGER PRIMARY KEY,
        booking_id INTEGER NOT NULL REFERENCES lesson_bookings(id),
        name TEXT NOT NULL, age INTEGER NOT NULL,
        ability_level TEXT NOT NULL,
        guardian_name TEXT NOT NULL DEFAULT '',
        guardian_phone TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_lesson_students_booking
            ON lesson_students(booking_id, id);
        CREATE TABLE rental_items (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        kind TEXT NOT NULL, size TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'available',
        daily_rate_cents INTEGER NOT NULL,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_rental_items_kind_status
            ON rental_items(kind, status);
        CREATE TABLE rentals (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        item_id INTEGER NOT NULL REFERENCES rental_items(id),
        booking_id INTEGER REFERENCES lesson_bookings(id),
        customer_name TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'out',
        out_at TEXT NOT NULL, due_at TEXT NOT NULL, in_at TEXT,
        daily_rate_cents INTEGER NOT NULL,
        periods INTEGER, charge_cents INTEGER,
        damage_cents INTEGER NOT NULL DEFAULT 0,
        total_cents INTEGER,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_rentals_item ON rentals(item_id, status);
        CREATE INDEX idx_rentals_due ON rentals(status, due_at);
        CREATE INDEX idx_rentals_booking ON rentals(booking_id, status);
        CREATE TABLE rental_damage (
        id INTEGER PRIMARY KEY,
        rental_id INTEGER NOT NULL REFERENCES rentals(id),
        description TEXT NOT NULL, charge_cents INTEGER NOT NULL,
        reported_at TEXT NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_rental_damage_rental ON rental_damage(rental_id, id);
        """,
    ),
)
