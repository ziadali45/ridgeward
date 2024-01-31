"""Schema migrations 6-11: deep operations."""

from __future__ import annotations

OPS_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        6,
        """
        CREATE TABLE teams (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'standby',
            zone_id INTEGER REFERENCES zones(id),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE team_members (
            id INTEGER PRIMARY KEY,
            team_id INTEGER NOT NULL REFERENCES teams(id),
            member_id INTEGER NOT NULL REFERENCES members(id),
            team_role TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            joined_at TEXT NOT NULL,
            left_at TEXT,
            UNIQUE (team_id, member_id)
        );
        CREATE INDEX idx_team_members_member ON team_members(member_id, status);
        CREATE TABLE dispatch_assignments (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            incident_id INTEGER NOT NULL REFERENCES incidents(id),
            team_id INTEGER NOT NULL REFERENCES teams(id),
            status TEXT NOT NULL DEFAULT 'assigned',
            assigned_at TEXT NOT NULL,
            en_route_at TEXT,
            on_scene_at TEXT,
            completed_at TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_dispatch_incident ON dispatch_assignments(incident_id, status);
        CREATE INDEX idx_dispatch_team ON dispatch_assignments(team_id, status);
        CREATE TABLE mutual_aid_requests (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            incident_id INTEGER NOT NULL REFERENCES incidents(id),
            agency TEXT NOT NULL,
            kind TEXT NOT NULL,
            requested_count INTEGER NOT NULL DEFAULT 1,
            status TEXT NOT NULL DEFAULT 'requested',
            requested_at TEXT NOT NULL,
            needed_by TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_mutual_aid_incident ON mutual_aid_requests(incident_id, status);
        """,
    ),
    (
        7,
        """
        CREATE TABLE patients (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            incident_id INTEGER NOT NULL REFERENCES incidents(id),
            age_band TEXT NOT NULL DEFAULT 'unknown',
            triage TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'under_care',
            complaint TEXT NOT NULL DEFAULT '',
            allergies TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_patients_incident ON patients(incident_id, status);
        CREATE TABLE assessments (
            id INTEGER PRIMARY KEY,
            patient_id INTEGER NOT NULL REFERENCES patients(id),
            assessed_at TEXT NOT NULL,
            assessor_member_id INTEGER REFERENCES members(id),
            kind TEXT NOT NULL DEFAULT 'primary',
            breathing_rate INTEGER,
            pulse INTEGER,
            spo2 INTEGER,
            systolic_bp INTEGER,
            diastolic_bp INTEGER,
            temperature_tenths_c INTEGER,
            gcs INTEGER,
            pain_score INTEGER,
            glucose_mg_dl INTEGER,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_assessments_patient ON assessments(patient_id, assessed_at);
        CREATE TABLE treatments (
            id INTEGER PRIMARY KEY,
            patient_id INTEGER NOT NULL REFERENCES patients(id),
            treated_at TEXT NOT NULL,
            kind TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            provider_member_id INTEGER REFERENCES members(id),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_treatments_patient ON treatments(patient_id, treated_at);
        CREATE TABLE handovers (
            id INTEGER PRIMARY KEY,
            patient_id INTEGER NOT NULL REFERENCES patients(id),
            handed_over_at TEXT NOT NULL,
            destination TEXT NOT NULL,
            receiving_party TEXT NOT NULL,
            transport_mode TEXT NOT NULL,
            summary TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_handovers_patient ON handovers(patient_id);
        """,
    ),
    (
        8,
        """
        CREATE TABLE control_paths (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            zone_id INTEGER NOT NULL REFERENCES zones(id),
            name TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            aspect TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE control_missions (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            path_id INTEGER NOT NULL REFERENCES control_paths(id),
            lead_member_id INTEGER NOT NULL REFERENCES members(id),
            method TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'planned',
            planned_at TEXT NOT NULL,
            started_at TEXT,
            completed_at TEXT,
            result TEXT,
            crown_depth_cm INTEGER,
            release_width_m INTEGER,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_missions_status ON control_missions(status, planned_at);
        CREATE TABLE material_stock (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            kind TEXT NOT NULL,
            name TEXT NOT NULL,
            unit TEXT NOT NULL DEFAULT 'each',
            quantity_on_hand INTEGER NOT NULL DEFAULT 0,
            storage_location TEXT NOT NULL DEFAULT '',
            low_threshold INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE material_movements (
            id INTEGER PRIMARY KEY,
            stock_id INTEGER NOT NULL REFERENCES material_stock(id),
            movement_kind TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            balance_after INTEGER NOT NULL,
            mission_id INTEGER REFERENCES control_missions(id),
            moved_at TEXT NOT NULL,
            recorded_by TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_movements_stock ON material_movements(stock_id, moved_at);
        """,
    ),
)
