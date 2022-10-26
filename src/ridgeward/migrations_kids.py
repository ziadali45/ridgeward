"""Childcare and kids club schema.

Migration 39 adds rooms in zones with an age band and a capacity
inside that band's ceiling, half- and full-day programmes with
exact-cent price, exact age bounds in months, a session window in
minutes after midnight, and a per-started-15-minutes late fee,
enrolments snapshotting price, sibling discount, session window,
and late rate with the child's birth date, exact age in months
on the session date, guardian, allergies, and medical notes,
authorised pickups per enrolment, member-linked carer duty rows
per room and day, one attendance row per enrolment with exact
check-in/out minutes and the settled late fee, and an incident
and illness log carrying parent-notification state. Append-only
like every era: a schema change is a new entry, never an edit to
a released migration.
"""

from __future__ import annotations

KIDS_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        39,
        """
        CREATE TABLE kids_rooms (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
        zone_id INTEGER NOT NULL REFERENCES zones(id),
        age_band TEXT NOT NULL, capacity INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'closed',
        status_reason TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_kids_rooms_zone_status ON kids_rooms(zone_id, status);
        CREATE INDEX idx_kids_rooms_band_status ON kids_rooms(age_band, status);
        CREATE TABLE kids_programmes (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
        kind TEXT NOT NULL, price_cents INTEGER NOT NULL,
        min_age_months INTEGER NOT NULL, max_age_months INTEGER NOT NULL,
        start_minute INTEGER NOT NULL, end_minute INTEGER NOT NULL,
        late_fee_cents INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'active',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_kids_programmes_kind_status ON kids_programmes(kind, status);
        CREATE TABLE kids_enrolments (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        programme_id INTEGER NOT NULL REFERENCES kids_programmes(id),
        room_id INTEGER NOT NULL REFERENCES kids_rooms(id),
        child_name TEXT NOT NULL, birth_date TEXT NOT NULL,
        session_date TEXT NOT NULL, age_months INTEGER NOT NULL,
        guardian_name TEXT NOT NULL, guardian_contact TEXT NOT NULL DEFAULT '',
        allergies TEXT NOT NULL DEFAULT '', medical_notes TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'enrolled',
        price_cents INTEGER NOT NULL, discount_pct INTEGER NOT NULL DEFAULT 0,
        discount_cents INTEGER NOT NULL DEFAULT 0, total_cents INTEGER NOT NULL,
        start_minute INTEGER NOT NULL, end_minute INTEGER NOT NULL,
        late_fee_cents INTEGER NOT NULL DEFAULT 0,
        cancellation_fee_cents INTEGER NOT NULL DEFAULT 0,
        refund_cents INTEGER NOT NULL DEFAULT 0,
        cancel_reason TEXT NOT NULL DEFAULT '', cancelled_at TEXT,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_kids_enrolments_room_day ON kids_enrolments(room_id, session_date, status);
        CREATE INDEX idx_kids_enrolments_programme_day
        ON kids_enrolments(programme_id, session_date, status);
        CREATE INDEX idx_kids_enrolments_guardian_day
        ON kids_enrolments(guardian_name, session_date, status);
        CREATE TABLE kids_pickups (
        id INTEGER PRIMARY KEY,
        enrolment_id INTEGER NOT NULL REFERENCES kids_enrolments(id),
        name TEXT NOT NULL, relationship TEXT NOT NULL DEFAULT 'other',
        phone TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'active',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_kids_pickups_enrolment ON kids_pickups(enrolment_id, status);
        CREATE TABLE kids_carers (
        id INTEGER PRIMARY KEY,
        room_id INTEGER NOT NULL REFERENCES kids_rooms(id),
        member_id INTEGER NOT NULL REFERENCES members(id),
        duty_date TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'assistant',
        status TEXT NOT NULL DEFAULT 'present',
        signed_in_at TEXT NOT NULL, signed_out_at TEXT,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_kids_carers_room_day ON kids_carers(room_id, duty_date, status);
        CREATE INDEX idx_kids_carers_member_day ON kids_carers(member_id, duty_date, status);
        CREATE TABLE kids_attendance (
        id INTEGER PRIMARY KEY,
        enrolment_id INTEGER NOT NULL UNIQUE REFERENCES kids_enrolments(id),
        room_id INTEGER NOT NULL REFERENCES kids_rooms(id),
        status TEXT NOT NULL DEFAULT 'present',
        checked_in_at TEXT NOT NULL, checked_out_at TEXT,
        pickup_name TEXT NOT NULL DEFAULT '',
        minutes_present INTEGER NOT NULL DEFAULT 0,
        late_minutes INTEGER NOT NULL DEFAULT 0,
        late_blocks INTEGER NOT NULL DEFAULT 0,
        late_fee_cents INTEGER NOT NULL DEFAULT 0,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_kids_attendance_room_status ON kids_attendance(room_id, status);
        CREATE TABLE kids_incidents (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        enrolment_id INTEGER NOT NULL REFERENCES kids_enrolments(id),
        kind TEXT NOT NULL, severity TEXT NOT NULL,
        occurred_at TEXT NOT NULL, description TEXT NOT NULL,
        action_taken TEXT NOT NULL DEFAULT '',
        parent_notified INTEGER NOT NULL DEFAULT 0, notified_at TEXT,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_kids_incidents_enrolment ON kids_incidents(enrolment_id, occurred_at);
        CREATE INDEX idx_kids_incidents_kind ON kids_incidents(kind, severity, occurred_at);
        """,
    ),
)
