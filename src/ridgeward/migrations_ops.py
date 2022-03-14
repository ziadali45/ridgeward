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
