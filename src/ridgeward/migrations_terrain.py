"""Boundary and terrain-park schema.

Migration 23 adds ski-area boundary segments with their checks and
repair tasks, and terrain-park features with inspections and scheduled
maintenance closures. Append-only like every era: a schema change is a
new entry, never an edit to a released migration.
"""

from __future__ import annotations

TERRAIN_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        23,
        """
        CREATE TABLE boundary_segments (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            zone_id INTEGER NOT NULL REFERENCES zones(id),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            length_m INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'ok',
            check_interval_days INTEGER NOT NULL DEFAULT 7,
            installed_on TEXT NOT NULL,
            last_checked_on TEXT,
            next_due_on TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_segments_zone_status ON boundary_segments(zone_id, status);
        CREATE INDEX idx_segments_due ON boundary_segments(status, next_due_on);
        CREATE TABLE boundary_checks (
            id INTEGER PRIMARY KEY,
            segment_id INTEGER NOT NULL REFERENCES boundary_segments(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            checked_at TEXT NOT NULL,
            result TEXT NOT NULL,
            condition_notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_boundary_checks_segment
            ON boundary_checks(segment_id, checked_at, id);
        CREATE TABLE boundary_repairs (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            segment_id INTEGER NOT NULL REFERENCES boundary_segments(id),
            title TEXT NOT NULL,
            assigned_member_id INTEGER REFERENCES members(id),
            priority TEXT NOT NULL DEFAULT 'normal',
            opened_on TEXT NOT NULL,
            due_on TEXT,
            status TEXT NOT NULL DEFAULT 'open',
            completed_on TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_boundary_repairs_segment
            ON boundary_repairs(segment_id, status);
        CREATE INDEX idx_boundary_repairs_due ON boundary_repairs(status, due_on);
        CREATE TABLE terrain_features (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            zone_id INTEGER NOT NULL REFERENCES zones(id),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            difficulty TEXT NOT NULL DEFAULT 'medium',
            status TEXT NOT NULL DEFAULT 'open',
            built_on TEXT NOT NULL,
            size_m INTEGER NOT NULL,
            last_inspected_on TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_features_zone_status ON terrain_features(zone_id, status);
        CREATE TABLE feature_inspections (
            id INTEGER PRIMARY KEY,
            feature_id INTEGER NOT NULL REFERENCES terrain_features(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            inspected_at TEXT NOT NULL,
            result TEXT NOT NULL,
            landing_condition TEXT NOT NULL DEFAULT 'good',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_feature_inspections_feature
            ON feature_inspections(feature_id, inspected_at, id);
        CREATE TABLE feature_closures (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            feature_id INTEGER NOT NULL REFERENCES terrain_features(id),
            starts_on TEXT NOT NULL,
            ends_on TEXT NOT NULL,
            reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'scheduled',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_feature_closures_feature
            ON feature_closures(feature_id, status, starts_on);
        """,
    ),
)
