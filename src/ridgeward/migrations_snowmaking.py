"""Snowmaking schema.

Migration 26 adds snow guns, water sources with their audited level
adjustments, forecast weather windows, production runs (planned,
started, completed, cancelled), and gun service tasks. Append-only
like every era: a schema change is a new entry, never an edit to a
released migration.
"""

from __future__ import annotations

SNOWMAKING_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        26,
        """
        CREATE TABLE snow_guns (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        zone_id INTEGER NOT NULL REFERENCES zones(id), name TEXT NOT NULL,
        kind TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'ready',
        rated_flow_lpm INTEGER NOT NULL, installed_on TEXT NOT NULL,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_snow_guns_zone_status ON snow_guns(zone_id, status);
        CREATE TABLE snow_sources (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
        capacity_litres INTEGER NOT NULL, level_litres INTEGER NOT NULL,
        refill_lpm INTEGER NOT NULL DEFAULT 0,
        low_level_pct INTEGER NOT NULL DEFAULT 20,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE TABLE snow_windows (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        starts_at TEXT NOT NULL, ends_at TEXT NOT NULL,
        wet_bulb_c_x10 INTEGER NOT NULL, wind_kmh INTEGER NOT NULL,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_snow_windows_span ON snow_windows(starts_at, ends_at);
        CREATE TABLE snow_runs (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        gun_id INTEGER NOT NULL REFERENCES snow_guns(id),
        source_id INTEGER NOT NULL REFERENCES snow_sources(id),
        operator_id INTEGER NOT NULL REFERENCES members(id),
        window_id INTEGER REFERENCES snow_windows(id),
        status TEXT NOT NULL DEFAULT 'planned',
        starts_at TEXT NOT NULL, ends_at TEXT NOT NULL,
        actual_started_at TEXT, actual_ended_at TEXT,
        planned_water_litres INTEGER, wet_bulb_c_x10 INTEGER,
        water_litres INTEGER, energy_kwh_x10 INTEGER, snow_depth_cm INTEGER,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_snow_runs_gun_span ON snow_runs(gun_id, status, starts_at);
        CREATE INDEX idx_snow_runs_source ON snow_runs(source_id, status);
        CREATE INDEX idx_snow_runs_window ON snow_runs(window_id, status);
        CREATE TABLE snow_source_adjustments (
        id INTEGER PRIMARY KEY,
        source_id INTEGER NOT NULL REFERENCES snow_sources(id),
        run_id INTEGER REFERENCES snow_runs(id),
        kind TEXT NOT NULL, litres INTEGER NOT NULL, reason TEXT NOT NULL,
        at TEXT NOT NULL, level_after_litres INTEGER NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_snow_adjustments_source
            ON snow_source_adjustments(source_id, at, id);
        CREATE TABLE snow_service_tasks (
        id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE,
        gun_id INTEGER NOT NULL REFERENCES snow_guns(id), title TEXT NOT NULL,
        priority TEXT NOT NULL DEFAULT 'normal',
        status TEXT NOT NULL DEFAULT 'open',
        assigned_member_id INTEGER REFERENCES members(id),
        opened_on TEXT NOT NULL, due_on TEXT NOT NULL, completed_on TEXT,
        notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_snow_service_gun ON snow_service_tasks(gun_id, status);
        CREATE INDEX idx_snow_service_due ON snow_service_tasks(status, due_on);
        """,
    ),
)
