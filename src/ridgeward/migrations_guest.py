"""Guest-services schema.

Migration 33 adds the lost-and-found register (kind, zone, found
time, storage location, retention deadline, and the claim, return,
and disposal outcomes), guest feedback and complaints with their
exact SLA deadlines, accessibility requests linked to rental
inventory by code and to a guide member, and group visits with
headcount, chaperones, and exact-cent lunch/equipment bundles.
Append-only like every era: a schema change is a new entry, never
an edit to a released migration.
"""

from __future__ import annotations

GUEST_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        33,
        """
        CREATE TABLE guest_lost_items (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        kind TEXT NOT NULL, description TEXT NOT NULL,
        distinguishing_detail TEXT NOT NULL,
        zone_id INTEGER NOT NULL REFERENCES zones(id),
        found_at TEXT NOT NULL, finder_name TEXT NOT NULL DEFAULT '',
        storage_location TEXT NOT NULL,
        valuable INTEGER NOT NULL DEFAULT 0,
        estimated_value_cents INTEGER,
        retention_days INTEGER NOT NULL, retention_until TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'stored',
        claimant_name TEXT NOT NULL DEFAULT '', claim_proof TEXT NOT NULL DEFAULT '',
        claimed_at TEXT, returned_at TEXT, disposed_on TEXT,
        disposal_method TEXT NOT NULL DEFAULT '',
        supervisor_note TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_guest_lost_status_retention
            ON guest_lost_items(status, retention_until);
        CREATE INDEX idx_guest_lost_zone_kind
            ON guest_lost_items(zone_id, kind);
        CREATE TABLE guest_feedback (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        kind TEXT NOT NULL, channel TEXT NOT NULL, category TEXT NOT NULL,
        severity TEXT NOT NULL, guest_name TEXT NOT NULL,
        contact TEXT NOT NULL DEFAULT '', summary TEXT NOT NULL,
        received_at TEXT NOT NULL,
        response_due_at TEXT NOT NULL, resolution_due_at TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'open',
        responded_at TEXT, response_text TEXT NOT NULL DEFAULT '',
        escalation_level INTEGER NOT NULL DEFAULT 0,
        escalated_at TEXT, escalation_reason TEXT NOT NULL DEFAULT '',
        closed_at TEXT, satisfaction_score INTEGER,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_guest_feedback_status_due
            ON guest_feedback(status, response_due_at, resolution_due_at);
        CREATE INDEX idx_guest_feedback_category
            ON guest_feedback(category, kind, severity);
        CREATE TABLE guest_access_requests (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        guest_name TEXT NOT NULL, kind TEXT NOT NULL,
        starts_at TEXT NOT NULL, ends_at TEXT NOT NULL,
        duration_minutes INTEGER NOT NULL,
        rental_item_id INTEGER REFERENCES rental_items(id),
        guide_member_id INTEGER REFERENCES members(id),
        companions INTEGER NOT NULL DEFAULT 0,
        needs TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'requested',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_guest_access_status_start
            ON guest_access_requests(status, starts_at);
        CREATE INDEX idx_guest_access_guide
            ON guest_access_requests(guide_member_id, starts_at);
        CREATE INDEX idx_guest_access_item
            ON guest_access_requests(rental_item_id, starts_at);
        CREATE TABLE guest_groups (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        kind TEXT NOT NULL, name TEXT NOT NULL,
        contact_name TEXT NOT NULL, visit_on TEXT NOT NULL,
        duration_hours INTEGER NOT NULL DEFAULT 4,
        headcount INTEGER NOT NULL, chaperone_count INTEGER NOT NULL DEFAULT 0,
        required_chaperones INTEGER NOT NULL,
        lunch_per_person_cents INTEGER NOT NULL DEFAULT 0,
        equipment_per_person_cents INTEGER NOT NULL DEFAULT 0,
        subtotal_cents INTEGER NOT NULL DEFAULT 0,
        discount_pct INTEGER NOT NULL DEFAULT 0,
        discount_cents INTEGER NOT NULL DEFAULT 0,
        total_cents INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'booked',
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_guest_groups_visit_status
            ON guest_groups(visit_on, status);
        CREATE INDEX idx_guest_groups_kind
            ON guest_groups(kind, status);
        """,
    ),
)
