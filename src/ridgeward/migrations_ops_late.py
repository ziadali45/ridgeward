"""Schema migrations 9-11: deep operations, continued.

Split from ``migrations_ops`` (6-8) at the version seam; the SQL
is verbatim and append-only, as every migration module states.
``migrations`` assembles the eras in version order and the store
checks contiguity before applying anything.
"""

from __future__ import annotations

OPS_LATE_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        9,
        """
        CREATE TABLE evacuation_plans (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            zone_id INTEGER NOT NULL REFERENCES zones(id),
            name TEXT NOT NULL,
            chair_count INTEGER NOT NULL,
            seats_per_chair INTEGER NOT NULL DEFAULT 4,
            status TEXT NOT NULL DEFAULT 'active',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE evacuation_events (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            plan_id INTEGER NOT NULL REFERENCES evacuation_plans(id),
            incident_id INTEGER REFERENCES incidents(id),
            lead_member_id INTEGER NOT NULL REFERENCES members(id),
            status TEXT NOT NULL DEFAULT 'in_progress',
            started_at TEXT NOT NULL,
            completed_at TEXT,
            chairs_cleared INTEGER NOT NULL DEFAULT 0,
            evacuees_lowered INTEGER NOT NULL DEFAULT 0,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_evac_events_plan ON evacuation_events(plan_id, status);
        CREATE TABLE evacuation_batches (
            id INTEGER PRIMARY KEY,
            event_id INTEGER NOT NULL REFERENCES evacuation_events(id),
            chair_number INTEGER NOT NULL,
            evacuees INTEGER NOT NULL,
            lowered_at TEXT NOT NULL,
            recorded_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (event_id, chair_number)
        );
        CREATE INDEX idx_evac_batches_event ON evacuation_batches(event_id);
        """,
    ),
    (
        10,
        """
        CREATE TABLE search_operations (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            incident_id INTEGER REFERENCES incidents(id),
            lead_member_id INTEGER NOT NULL REFERENCES members(id),
            status TEXT NOT NULL DEFAULT 'planning',
            subject_description TEXT NOT NULL DEFAULT '',
            started_at TEXT,
            ended_at TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE search_areas (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            operation_id INTEGER NOT NULL REFERENCES search_operations(id),
            zone_id INTEGER REFERENCES zones(id),
            name TEXT NOT NULL,
            method TEXT NOT NULL DEFAULT 'grid',
            status TEXT NOT NULL DEFAULT 'pending',
            priority INTEGER NOT NULL DEFAULT 3,
            probability_percent INTEGER NOT NULL DEFAULT 0,
            coverage_percent INTEGER NOT NULL DEFAULT 0,
            assigned_team_id INTEGER REFERENCES teams(id),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_search_areas_op ON search_areas(operation_id, status);
        CREATE TABLE search_clues (
            id INTEGER PRIMARY KEY,
            operation_id INTEGER NOT NULL REFERENCES search_operations(id),
            area_id INTEGER REFERENCES search_areas(id),
            kind TEXT NOT NULL,
            significance TEXT NOT NULL DEFAULT 'low',
            found_at TEXT NOT NULL,
            location TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL,
            reported_by_member_id INTEGER REFERENCES members(id),
            verified INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_search_clues_op ON search_clues(operation_id, found_at);
        """,
    ),
    (
        11,
        """
        CREATE TABLE courses (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            certification_kind TEXT NOT NULL,
            duration_minutes INTEGER NOT NULL,
            provider TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE course_sessions (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            course_id INTEGER NOT NULL REFERENCES courses(id),
            starts_at TEXT NOT NULL,
            ends_at TEXT NOT NULL,
            location TEXT NOT NULL DEFAULT '',
            instructor_member_id INTEGER REFERENCES members(id),
            capacity INTEGER NOT NULL DEFAULT 20,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE attendance (
            id INTEGER PRIMARY KEY,
            session_id INTEGER NOT NULL REFERENCES course_sessions(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            status TEXT NOT NULL DEFAULT 'registered',
            score_percent INTEGER,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (session_id, member_id)
        );
        CREATE INDEX idx_attendance_member ON attendance(member_id, status);
        CREATE TABLE competency_signoffs (
            id INTEGER PRIMARY KEY,
            member_id INTEGER NOT NULL REFERENCES members(id),
            certification_kind TEXT NOT NULL,
            assessor_member_id INTEGER NOT NULL REFERENCES members(id),
            signed_off_on TEXT NOT NULL,
            result TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_signoffs_member ON competency_signoffs(member_id, certification_kind);
        CREATE TABLE availability_blocks (
            id INTEGER PRIMARY KEY,
            member_id INTEGER NOT NULL REFERENCES members(id),
            kind TEXT NOT NULL,
            starts_at TEXT NOT NULL,
            ends_at TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_availability_member ON availability_blocks(member_id, starts_at, ends_at);
        CREATE TABLE pay_rates (
            id INTEGER PRIMARY KEY,
            member_id INTEGER NOT NULL REFERENCES members(id),
            hourly_rate_cents INTEGER NOT NULL,
            effective_from TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (member_id, effective_from)
        );
        """,
    ),
)
