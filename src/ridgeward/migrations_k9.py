"""Avalanche rescue dog (K9) programme schema.

Migration 28 adds the dog register and everything that hangs off it:
certifications assessed independently of the handler, training
sessions, deployments to incidents (open until the dog returns with
an outcome), veterinary visits, and exact weight logs. Append-only
like every era: a schema change is a new entry, never an edit to a
released migration.
"""

from __future__ import annotations

K9_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        28,
        """
        CREATE TABLE k9_dogs (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            breed TEXT NOT NULL,
            born_on TEXT NOT NULL,
            sex TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'training',
            handler_id INTEGER NOT NULL REFERENCES members(id),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_k9_dogs_status ON k9_dogs(status, code);
        CREATE INDEX idx_k9_dogs_handler ON k9_dogs(handler_id, status);
        CREATE TABLE k9_certifications (
            id INTEGER PRIMARY KEY,
            dog_id INTEGER NOT NULL REFERENCES k9_dogs(id),
            kind TEXT NOT NULL,
            issued_on TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            assessor_id INTEGER NOT NULL REFERENCES members(id),
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_k9_certs_dog_kind
            ON k9_certifications(dog_id, kind, expires_on);
        CREATE INDEX idx_k9_certs_expiry ON k9_certifications(expires_on, kind);
        CREATE TABLE k9_training_sessions (
            id INTEGER PRIMARY KEY,
            dog_id INTEGER NOT NULL REFERENCES k9_dogs(id),
            handler_id INTEGER NOT NULL REFERENCES members(id),
            on_date TEXT NOT NULL,
            kind TEXT NOT NULL,
            duration_minutes INTEGER NOT NULL,
            result TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_k9_training_dog_date
            ON k9_training_sessions(dog_id, on_date);
        CREATE INDEX idx_k9_training_handler_date
            ON k9_training_sessions(handler_id, on_date);
        CREATE TABLE k9_deployments (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            dog_id INTEGER NOT NULL REFERENCES k9_dogs(id),
            incident_id INTEGER NOT NULL REFERENCES incidents(id),
            handler_id INTEGER NOT NULL REFERENCES members(id),
            substitute_reason TEXT NOT NULL DEFAULT '',
            deployed_at TEXT NOT NULL,
            returned_at TEXT,
            outcome TEXT,
            area_searched_m2 INTEGER NOT NULL DEFAULT 0,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_k9_deployments_dog_when
            ON k9_deployments(dog_id, deployed_at);
        CREATE INDEX idx_k9_deployments_incident
            ON k9_deployments(incident_id, deployed_at);
        CREATE INDEX idx_k9_deployments_handler
            ON k9_deployments(handler_id, deployed_at);
        CREATE TABLE k9_vet_visits (
            id INTEGER PRIMARY KEY,
            dog_id INTEGER NOT NULL REFERENCES k9_dogs(id),
            on_date TEXT NOT NULL,
            kind TEXT NOT NULL,
            vet_name TEXT NOT NULL,
            next_due_on TEXT,
            cleared INTEGER NOT NULL DEFAULT 0,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_k9_vet_dog_date ON k9_vet_visits(dog_id, on_date, id);
        CREATE TABLE k9_weight_logs (
            id INTEGER PRIMARY KEY,
            dog_id INTEGER NOT NULL REFERENCES k9_dogs(id),
            on_date TEXT NOT NULL,
            kg_x10 INTEGER NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_k9_weight_dog_date ON k9_weight_logs(dog_id, on_date, id);
        """,
    ),
)
