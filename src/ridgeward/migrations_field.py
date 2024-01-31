"""Field-operations schema era: telemetry, snowpack, grooming, fleet,
radio, billing, volunteers, and signage (migrations 12-13; 14-15 in ``migrations_field_late``).

Append-only like every era: a schema change is a new entry, never an
edit to a released migration.
"""

from __future__ import annotations

FIELD_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        12,
        """
        CREATE TABLE weather_stations (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            zone_id INTEGER REFERENCES zones(id),
            name TEXT NOT NULL,
            elevation_m INTEGER,
            status TEXT NOT NULL DEFAULT 'active',
            installed_on TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE weather_readings (
            id INTEGER PRIMARY KEY,
            station_id INTEGER NOT NULL REFERENCES weather_stations(id),
            recorded_at TEXT NOT NULL,
            temperature_c INTEGER,
            wind_kph INTEGER,
            gust_kph INTEGER,
            humidity_pct INTEGER,
            pressure_hpa INTEGER,
            snow_depth_cm INTEGER,
            new_snow_cm INTEGER,
            battery_pct INTEGER,
            created_at TEXT NOT NULL,
            UNIQUE (station_id, recorded_at)
        );
        CREATE INDEX idx_readings_station_time
            ON weather_readings(station_id, recorded_at);
        CREATE TABLE weather_alerts (
            id INTEGER PRIMARY KEY,
            station_id INTEGER NOT NULL REFERENCES weather_stations(id),
            reading_id INTEGER NOT NULL REFERENCES weather_readings(id),
            kind TEXT NOT NULL,
            severity TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            detail TEXT NOT NULL,
            acknowledged_by TEXT,
            acknowledged_at TEXT,
            resolved_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (reading_id, kind)
        );
        CREATE INDEX idx_alerts_status ON weather_alerts(status, severity);
        CREATE TABLE snow_pits (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            zone_id INTEGER REFERENCES zones(id),
            observer_member_id INTEGER REFERENCES members(id),
            dug_at TEXT NOT NULL,
            elevation_m INTEGER,
            aspect TEXT NOT NULL,
            slope_degrees INTEGER NOT NULL,
            total_depth_cm INTEGER NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE snow_layers (
            id INTEGER PRIMARY KEY,
            pit_id INTEGER NOT NULL REFERENCES snow_pits(id),
            depth_top_cm INTEGER NOT NULL,
            thickness_cm INTEGER NOT NULL,
            hardness TEXT NOT NULL,
            grain_type TEXT NOT NULL,
            temperature_c INTEGER,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_layers_pit ON snow_layers(pit_id, depth_top_cm);
        CREATE TABLE stability_tests (
            id INTEGER PRIMARY KEY,
            pit_id INTEGER NOT NULL REFERENCES snow_pits(id),
            kind TEXT NOT NULL,
            result TEXT NOT NULL,
            score INTEGER,
            fracture_depth_cm INTEGER,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_stability_pit ON stability_tests(pit_id, kind);
        """,
    ),
    (
        13,
        """
        CREATE TABLE vehicles (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'in_service',
            odometer_km INTEGER NOT NULL DEFAULT 0,
            engine_hours INTEGER NOT NULL DEFAULT 0,
            acquired_on TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE maintenance_records (
            id INTEGER PRIMARY KEY,
            vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
            kind TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'scheduled',
            due_on TEXT,
            due_odometer_km INTEGER,
            completed_on TEXT,
            cost_cents INTEGER,
            vendor TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_maintenance_vehicle
            ON maintenance_records(vehicle_id, status, due_on);
        CREATE TABLE fuel_logs (
            id INTEGER PRIMARY KEY,
            vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
            logged_at TEXT NOT NULL,
            litres_tenths INTEGER NOT NULL,
            odometer_km INTEGER NOT NULL,
            cost_cents INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_fuel_vehicle ON fuel_logs(vehicle_id, logged_at);
        CREATE TABLE grooming_runs (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            zone_id INTEGER NOT NULL REFERENCES zones(id),
            vehicle_id INTEGER REFERENCES vehicles(id),
            operator_member_id INTEGER REFERENCES members(id),
            status TEXT NOT NULL DEFAULT 'planned',
            pattern TEXT NOT NULL DEFAULT 'corduroy',
            planned_start TEXT NOT NULL,
            started_at TEXT,
            ended_at TEXT,
            pass_count INTEGER,
            fuel_litres_tenths INTEGER,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_grooming_zone_status ON grooming_runs(zone_id, status);
        CREATE TABLE grooming_plans (
            id INTEGER PRIMARY KEY,
            zone_id INTEGER NOT NULL REFERENCES zones(id),
            weekday TEXT NOT NULL,
            target_time TEXT NOT NULL,
            pattern TEXT NOT NULL DEFAULT 'corduroy',
            priority INTEGER NOT NULL DEFAULT 3,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            UNIQUE (zone_id, weekday)
        );
        """,
    ),
)
