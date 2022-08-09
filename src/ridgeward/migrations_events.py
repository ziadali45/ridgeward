"""Events schema.

Migration 33 adds the event register (kind, zone, start and end,
exact-cent entry fee, capacity, course), member officials, entries
with their category, bib, and exact paid/refunded cents, one result
per entry with an exact-millisecond finish time, and protests whose
upheld decision amends a result. Append-only like every era: a
schema change is a new entry, never an edit to a released migration.
"""

from __future__ import annotations

EVENTS_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        33,
        """
        CREATE TABLE events (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL, kind TEXT NOT NULL,
        zone_id INTEGER NOT NULL REFERENCES zones(id),
        starts_at TEXT NOT NULL, ends_at TEXT NOT NULL,
        entry_fee_cents INTEGER NOT NULL, capacity INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'draft',
        course_name TEXT NOT NULL DEFAULT '',
        course_length_m INTEGER, course_vertical_m INTEGER,
        protest_window_minutes INTEGER NOT NULL DEFAULT 30,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_events_status_start ON events(status, starts_at);
        CREATE INDEX idx_events_zone_kind ON events(zone_id, kind);
        CREATE TABLE event_officials (
        id INTEGER PRIMARY KEY,
        event_id INTEGER NOT NULL REFERENCES events(id),
        member_id INTEGER NOT NULL REFERENCES members(id),
        role TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        UNIQUE(event_id, member_id, role)
        );
        CREATE INDEX idx_event_officials_event
            ON event_officials(event_id, role);
        CREATE TABLE event_entries (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        event_id INTEGER NOT NULL REFERENCES events(id),
        entrant_name TEXT NOT NULL, birth_date TEXT NOT NULL,
        sex TEXT NOT NULL, age_at_start INTEGER NOT NULL,
        category TEXT NOT NULL, bib_number INTEGER,
        status TEXT NOT NULL DEFAULT 'entered',
        fee_due_cents INTEGER NOT NULL, fee_paid_cents INTEGER NOT NULL,
        fee_refunded_cents INTEGER NOT NULL DEFAULT 0,
        entered_on TEXT NOT NULL, checked_in_at TEXT,
        withdrawn_on TEXT, refund_reason TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_event_entries_event_status
            ON event_entries(event_id, status, id);
        CREATE INDEX idx_event_entries_category
            ON event_entries(event_id, category, status);
        CREATE UNIQUE INDEX idx_event_entries_bib
            ON event_entries(event_id, bib_number)
            WHERE bib_number IS NOT NULL
            AND status NOT IN ('withdrawn', 'refunded');
        CREATE TABLE event_results (
        id INTEGER PRIMARY KEY,
        entry_id INTEGER NOT NULL UNIQUE REFERENCES event_entries(id),
        event_id INTEGER NOT NULL REFERENCES events(id),
        outcome TEXT NOT NULL, finish_time_ms INTEGER,
        recorded_at TEXT NOT NULL, amendments INTEGER NOT NULL DEFAULT 0,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_event_results_event
            ON event_results(event_id, outcome, finish_time_ms);
        CREATE TABLE event_protests (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        event_id INTEGER NOT NULL REFERENCES events(id),
        entry_id INTEGER NOT NULL REFERENCES event_entries(id),
        filed_by TEXT NOT NULL, filed_at TEXT NOT NULL,
        grounds TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'filed',
        decided_at TEXT, decision_notes TEXT NOT NULL DEFAULT '',
        amended_outcome TEXT, amended_finish_time_ms INTEGER,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_event_protests_event
            ON event_protests(event_id, status, filed_at);
        """,
    ),
)
