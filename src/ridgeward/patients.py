"""Patients attached to incidents, with triage and care status.

Privacy-conscious by design: a patient is a code, an age band, and a
clinical picture — no names or identity documents are stored. The number
of patient records may not exceed the incident's declared patient count,
so the rescue record and the care record cannot silently disagree.
"""

from __future__ import annotations

import sqlite3

from ridgeward import audit, incidents, records, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_datetime, now_utc
from ridgeward.validation import optional_text, require_choice, require_code

_PATIENT_SELECT = (
    "SELECT p.*, i.code AS incident_code FROM patients p JOIN incidents i ON i.id = p.incident_id "
)
_PATIENT_FIELDS = (
    "id",
    "code",
    "incident_code",
    "age_band",
    "triage",
    "status",
    "complaint",
    "allergies",
    "notes",
)


def _patient_dict(row: sqlite3.Row) -> dict[str, object]:
    return records.row_dict(row, _PATIENT_FIELDS)


def get_patient(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _PATIENT_SELECT + "WHERE p.code = ?", code, "patient", "patient_not_found"
    )
    return _patient_dict(row)


def create_patient(
    store: Store,
    actor: str,
    *,
    code: str,
    incident_code: str,
    triage: str,
    age_band: str = "unknown",
    complaint: str = "",
    allergies: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "patient code")
    clean_triage = require_choice(triage, "triage", vocab.TRIAGE_CATEGORIES)
    clean_age = require_choice(age_band, "age_band", vocab.AGE_BANDS)
    clean_complaint = optional_text(complaint, "complaint", max_length=500)
    clean_allergies = optional_text(allergies, "allergies", max_length=500)
    clean_notes = optional_text(notes, "notes")
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        incident = incidents.get_incident(store.conn, incident_code)
        if incident["status"] in ("resolved", "cancelled"):
            raise ConflictError(
                f"incident {incident['code']} is {incident['status']} and takes no patients",
                code="incident_terminal",
            )
        records.ensure_code_available(
            store.conn, "patients", clean_code, "patient", "duplicate_patient_code"
        )
        declared = int(str(incident["patient_count"]))
        existing = store.conn.execute(
            "SELECT COUNT(*) AS n FROM patients WHERE incident_id = ?",
            (records.record_id(incident),),
        ).fetchone()
        if declared > 0 and int(existing["n"]) >= declared:
            raise ConflictError(
                f"incident {incident['code']} declares {declared} patient(s) and "
                f"already has {existing['n']} patient record(s); "
                "correct the incident count first",
                code="patient_count_exceeded",
            )
        cursor = store.conn.execute(
            "INSERT INTO patients(code, incident_id, age_band, triage, status, complaint, "
            "allergies, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'under_care', ?, ?, ?, ?, ?)",
            (
                clean_code,
                records.record_id(incident),
                clean_age,
                clean_triage,
                clean_complaint,
                clean_allergies,
                clean_notes,
                stamp,
                stamp,
            ),
        )
        audit.record(
            store.conn,
            actor,
            "create",
            "patient",
            int(cursor.lastrowid or 0),
            {"code": clean_code, "incident": incident["code"], "triage": clean_triage},
        )
    return get_patient(store.conn, clean_code)


def set_patient_status(
    store: Store, actor: str, code: str, status: str, *, triage: str | None = None
) -> dict[str, object]:
    clean_status = require_choice(status, "status", vocab.PATIENT_STATUSES)
    clean_triage = require_choice(triage, "triage", vocab.TRIAGE_CATEGORIES) if triage else None
    with store.write_transaction():
        patient = get_patient(store.conn, code)
        current = str(patient["status"])
        if clean_status != current:
            records.require_transition(
                vocab.PATIENT_TRANSITIONS, current, clean_status, "patient", str(patient["code"])
            )
        elif clean_triage is None or clean_triage == patient["triage"]:
            raise ValidationError(
                f"patient {patient['code']} is already {clean_status}", code="no_changes"
            )
        store.conn.execute(
            "UPDATE patients SET status = ?, triage = COALESCE(?, triage), updated_at = ? "
            "WHERE id = ?",
            (clean_status, clean_triage, format_datetime(now_utc()), records.record_id(patient)),
        )
        audit.record(
            store.conn,
            actor,
            "status",
            "patient",
            records.record_id(patient),
            {"code": patient["code"], "from": current, "to": clean_status},
        )
    return get_patient(store.conn, code)


def list_patients(
    conn: sqlite3.Connection,
    *,
    incident_code: str | None = None,
    status: str | None = None,
    triage: str | None = None,
) -> list[dict[str, object]]:
    incident_pk = (
        records.record_id(incidents.get_incident(conn, incident_code)) if incident_code else None
    )
    clean_status = require_choice(status, "status", vocab.PATIENT_STATUSES) if status else None
    clean_triage = require_choice(triage, "triage", vocab.TRIAGE_CATEGORIES) if triage else None
    rows = conn.execute(
        _PATIENT_SELECT + "WHERE (? IS NULL OR p.incident_id = ?) AND (? IS NULL OR p.status = ?) "
        "AND (? IS NULL OR p.triage = ?) ORDER BY p.triage, p.code",
        (incident_pk, incident_pk, clean_status, clean_status, clean_triage, clean_triage),
    ).fetchall()
    return [_patient_dict(row) for row in rows]


def patient_summary(conn: sqlite3.Connection) -> dict[str, object]:
    by_triage = conn.execute(
        "SELECT triage, COUNT(*) AS n FROM patients GROUP BY triage ORDER BY triage"
    ).fetchall()
    by_status = conn.execute(
        "SELECT status, COUNT(*) AS n FROM patients GROUP BY status ORDER BY status"
    ).fetchall()
    care = conn.execute(
        "SELECT (SELECT COUNT(*) FROM assessments) AS assessments, "
        "(SELECT COUNT(*) FROM treatments) AS treatments, "
        "(SELECT COUNT(*) FROM handovers) AS handovers, "
        "(SELECT COUNT(*) FROM patients WHERE status = 'under_care') AS under_care"
    ).fetchone()
    return {
        "by_triage": {row["triage"]: row["n"] for row in by_triage},
        "by_status": {row["status"]: row["n"] for row in by_status},
        "assessments": care["assessments"],
        "treatments": care["treatments"],
        "handovers": care["handovers"],
        "under_care": care["under_care"],
    }
