"""Scheduling-era schema: coverage requirements, member availability
declarations, rest rules, and generated plans (migration 20).

A plan slot is one seat of one requirement on one date. Filled and
unfilled seats share ``plan_assignments`` so a gap is a stored fact with
its explanation, not the absence of a row.
"""

from __future__ import annotations

SCHEDULE_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        20,
        """
        CREATE TABLE coverage_requirements (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            zone_id INTEGER NOT NULL REFERENCES zones(id),
            role TEXT NOT NULL,
            min_count INTEGER NOT NULL DEFAULT 1,
            weekdays TEXT NOT NULL DEFAULT '',
            starts_on TEXT,
            ends_on TEXT,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'normal',
            status TEXT NOT NULL DEFAULT 'active',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_requirements_zone_role
            ON coverage_requirements(zone_id, role, status);
        CREATE TABLE schedule_availability (
            id INTEGER PRIMARY KEY,
            member_id INTEGER NOT NULL REFERENCES members(id),
            on_date TEXT NOT NULL,
            kind TEXT NOT NULL,
            start_time TEXT,
            end_time TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_schedule_availability_member
            ON schedule_availability(member_id, on_date);
        CREATE INDEX idx_schedule_availability_date
            ON schedule_availability(on_date, kind);
        CREATE TABLE rest_rules (
            id INTEGER PRIMARY KEY,
            role TEXT NOT NULL UNIQUE,
            min_rest_hours INTEGER NOT NULL,
            max_consecutive_days INTEGER NOT NULL,
            max_hours_7d INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        INSERT INTO rest_rules(role, min_rest_hours, max_consecutive_days,
            max_hours_7d, created_at, updated_at)
            VALUES ('global', 12, 5, 48, '2026-01-01T00:00:00', '2026-01-01T00:00:00');
        CREATE TABLE schedule_plans (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            starts_on TEXT NOT NULL,
            ends_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            force_approved INTEGER NOT NULL DEFAULT 0,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            approved_at TEXT
        );
        CREATE INDEX idx_schedule_plans_window
            ON schedule_plans(starts_on, ends_on, status);
        CREATE TABLE plan_assignments (
            id INTEGER PRIMARY KEY,
            plan_id INTEGER NOT NULL REFERENCES schedule_plans(id),
            requirement_id INTEGER NOT NULL REFERENCES coverage_requirements(id),
            member_id INTEGER REFERENCES members(id),
            zone_id INTEGER NOT NULL REFERENCES zones(id),
            role TEXT NOT NULL,
            priority TEXT NOT NULL,
            on_date TEXT NOT NULL,
            seat INTEGER NOT NULL,
            starts_at TEXT NOT NULL,
            ends_at TEXT NOT NULL,
            status TEXT NOT NULL,
            explanation TEXT NOT NULL DEFAULT '{}',
            shift_code TEXT,
            created_at TEXT NOT NULL,
            UNIQUE (plan_id, requirement_id, on_date, seat)
        );
        CREATE INDEX idx_plan_assignments_plan
            ON plan_assignments(plan_id, on_date, status);
        CREATE INDEX idx_plan_assignments_member
            ON plan_assignments(member_id, starts_at, ends_at);
        """,
    ),
)
