"""Incident debrief and lessons-learned schema.

Migration 23 adds the post-incident review workflow: debriefs of
resolved or cancelled incidents, their attendees with attendance,
lessons recorded while a debrief is held, follow-up actions with an
owner and due date, and independent progress reviews of those
actions. Append-only like every era: a schema change is a new entry,
never an edit to a released migration.
"""

from __future__ import annotations

DEBRIEF_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        23,
        """
        CREATE TABLE debriefs (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            incident_id INTEGER NOT NULL REFERENCES incidents(id),
            facilitator_id INTEGER NOT NULL REFERENCES members(id),
            scheduled_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'scheduled',
            summary TEXT NOT NULL DEFAULT '',
            no_lessons_statement TEXT NOT NULL DEFAULT '',
            held_at TEXT,
            closed_at TEXT,
            cancelled_at TEXT,
            cancel_reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_debriefs_incident ON debriefs(incident_id, status);
        CREATE INDEX idx_debriefs_facilitator ON debriefs(facilitator_id, status);
        CREATE INDEX idx_debriefs_status_when ON debriefs(status, scheduled_at);
        CREATE TABLE debrief_attendees (
            id INTEGER PRIMARY KEY,
            debrief_id INTEGER NOT NULL REFERENCES debriefs(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            role TEXT NOT NULL,
            attended INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (debrief_id, member_id)
        );
        CREATE INDEX idx_debrief_attendees_member
            ON debrief_attendees(member_id, attended);
        CREATE TABLE debrief_lessons (
            id INTEGER PRIMARY KEY,
            debrief_id INTEGER NOT NULL REFERENCES debriefs(id),
            category TEXT NOT NULL,
            severity TEXT NOT NULL,
            text TEXT NOT NULL,
            recorded_by_id INTEGER NOT NULL REFERENCES members(id),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_debrief_lessons_debrief
            ON debrief_lessons(debrief_id, category, severity);
        CREATE TABLE debrief_actions (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            debrief_id INTEGER NOT NULL REFERENCES debriefs(id),
            lesson_id INTEGER REFERENCES debrief_lessons(id),
            title TEXT NOT NULL,
            owner_id INTEGER NOT NULL REFERENCES members(id),
            due_on TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'normal',
            status TEXT NOT NULL DEFAULT 'open',
            completed_on TEXT,
            evidence TEXT NOT NULL DEFAULT '',
            drop_reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_debrief_actions_status_due
            ON debrief_actions(status, due_on);
        CREATE INDEX idx_debrief_actions_owner
            ON debrief_actions(owner_id, status);
        CREATE INDEX idx_debrief_actions_debrief
            ON debrief_actions(debrief_id, status);
        CREATE TABLE debrief_action_reviews (
            id INTEGER PRIMARY KEY,
            action_id INTEGER NOT NULL REFERENCES debrief_actions(id),
            reviewer_id INTEGER NOT NULL REFERENCES members(id),
            reviewed_at TEXT NOT NULL,
            verdict TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_debrief_reviews_action
            ON debrief_action_reviews(action_id, reviewed_at, id);
        """,
    ),
)
