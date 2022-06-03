"""Wellness schema: daily check-ins, exposure logs, stand-downs.

Migration 23 adds member wellness/fatigue management. Check-ins are
unique per member and date (resubmission updates in place), exposure
logs carry exact minutes through their start/end stamps plus integer
tenths for temperature, and stand-downs are rest orders whose expiry
is derived from ``ends_on`` rather than stored. Append-only like every
era: a schema change is a new entry, never an edit.
"""

from __future__ import annotations

WELLNESS_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        23,
        """
        CREATE TABLE wellness_checkins (
            id INTEGER PRIMARY KEY,
            member_id INTEGER NOT NULL REFERENCES members(id),
            on_date TEXT NOT NULL,
            sleep_minutes INTEGER NOT NULL,
            fatigue INTEGER NOT NULL,
            soreness INTEGER NOT NULL,
            illness INTEGER NOT NULL DEFAULT 0,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (member_id, on_date)
        );
        CREATE INDEX idx_checkins_date ON wellness_checkins(on_date, member_id);
        CREATE TABLE exposure_logs (
            id INTEGER PRIMARY KEY,
            member_id INTEGER NOT NULL REFERENCES members(id),
            zone_id INTEGER REFERENCES zones(id),
            kind TEXT NOT NULL,
            started_at TEXT NOT NULL,
            ended_at TEXT NOT NULL,
            altitude_m INTEGER,
            temperature_c_x10 INTEGER,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_exposure_member_window
            ON exposure_logs(member_id, started_at, ended_at);
        CREATE INDEX idx_exposure_zone_window
            ON exposure_logs(zone_id, started_at);
        CREATE TABLE stand_downs (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            member_id INTEGER NOT NULL REFERENCES members(id),
            ordered_by_id INTEGER NOT NULL REFERENCES members(id),
            starts_on TEXT NOT NULL,
            ends_on TEXT NOT NULL,
            reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            cleared_by_id INTEGER REFERENCES members(id),
            cleared_on TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_stand_downs_member_window
            ON stand_downs(member_id, starts_on, ends_on);
        CREATE INDEX idx_stand_downs_status ON stand_downs(status, ends_on);
        """,
    ),
)
