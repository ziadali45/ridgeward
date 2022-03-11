"""Patient care records: assessments, treatments, and handovers.

Vitals are range-checked against plausible physiology and refused when
outside — never clamped. Care can only be recorded while the patient is
under care or being transported, and a handover closes the care episode.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from ridgeward import audit, incidents, members, patients, records, vocab
from ridgeward.errors import CertificationError, ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_datetime, now_utc, parse_datetime, parse_stored_datetime
from ridgeward.validation import optional_int, optional_text, require_choice, require_text

VITAL_FIELDS = tuple(vocab.VITAL_RANGES)
_CARE_OPEN_STATUSES = ("under_care", "transported")


def _open_patient(store: Store, patient_code: str) -> dict[str, object]:
    patient = patients.get_patient(store.conn, patient_code)
    if patient["status"] not in _CARE_OPEN_STATUSES:
        raise ConflictError(
            f"patient {patient['code']} is {patient['status']} and takes no care records",
            code="patient_closed",
        )
    return patient


def _care_time(store: Store, patient: dict[str, object], value: str | None, field: str) -> datetime:
    when = parse_datetime(value, field) if value else now_utc()
    if when > now_utc():
        raise ValidationError(f"{field} must not be in the future", code="date_in_future")
    incident = incidents.get_incident(store.conn, str(patient["incident_code"]))
    if when < parse_stored_datetime(str(incident["reported_at"])):
        raise ValidationError(
            f"{field} must not precede the incident report", code="date_before_report"
        )
    return when


def _checked_provider(
    store: Store, member_code: str | None, when: datetime, role_label: str
) -> int | None:
    if member_code is None:
        return None
    member = members.get_member(store.conn, member_code)
    if member["status"] != "active":
        raise ConflictError(
            f"member {member['code']} is {member['status']}, not active",
            code="member_not_active",
        )
    held = members.valid_certification_kinds(store.conn, records.record_id(member), when.date())
    if "first_aid" not in held:
        raise CertificationError(
            f"{role_label} {member['code']} lacks valid first_aid certification "
            f"on {when.date().isoformat()}"
        )
    return records.record_id(member)


def record_assessment(
    store: Store,
    actor: str,
    *,
    patient_code: str,
    kind: str = "primary",
    assessed_at: str | None = None,
    assessor_member_code: str | None = None,
    notes: str = "",
    **vitals: int | None,
) -> dict[str, object]:
    clean_kind = require_choice(kind, "kind", vocab.ASSESSMENT_KINDS)
    unknown = sorted(set(vitals) - set(VITAL_FIELDS))
    if unknown:
        raise ValidationError(f"unknown vital field(s): {', '.join(unknown)}", code="unknown_field")
    clean_vitals: dict[str, int | None] = {}
    for field in VITAL_FIELDS:
        low, high = vocab.VITAL_RANGES[field]
        clean_vitals[field] = optional_int(vitals.get(field), field, minimum=low, maximum=high)
    if all(value is None for value in clean_vitals.values()):
        raise ValidationError("an assessment must record at least one vital sign", code="no_vitals")
    systolic = clean_vitals["systolic_bp"]
    diastolic = clean_vitals["diastolic_bp"]
    if systolic is not None and diastolic is not None and diastolic >= systolic:
        raise ValidationError(
            f"diastolic_bp ({diastolic}) must be below systolic_bp ({systolic})",
            code="bp_inverted",
        )
    clean_notes = optional_text(notes, "notes", max_length=1000)
    with store.write_transaction():
        patient = _open_patient(store, patient_code)
        when = _care_time(store, patient, assessed_at, "assessed_at")
        assessor_pk = _checked_provider(store, assessor_member_code, when, "assessor")
        columns = ", ".join(VITAL_FIELDS)
        placeholders = ", ".join("?" for _ in VITAL_FIELDS)
        cursor = store.conn.execute(
            f"INSERT INTO assessments(patient_id, assessed_at, assessor_member_id, kind, "
            f"{columns}, notes, created_at) VALUES (?, ?, ?, ?, {placeholders}, ?, ?)",
            (
                records.record_id(patient),
                format_datetime(when),
                assessor_pk,
                clean_kind,
                *(clean_vitals[field] for field in VITAL_FIELDS),
                clean_notes,
                format_datetime(now_utc()),
            ),
        )
        new_id = int(cursor.lastrowid or 0)
        audit.record(
            store.conn,
            actor,
            "assess",
            "patient",
            records.record_id(patient),
            {"code": patient["code"], "kind": clean_kind},
        )
    return get_assessment(store.conn, new_id)


def get_assessment(conn: sqlite3.Connection, assessment_id: int) -> dict[str, object]:
    row = conn.execute(_ASSESSMENT_SELECT + "WHERE a.id = ?", (assessment_id,)).fetchone()
    return records.row_dict(row, _ASSESSMENT_FIELDS)


_ASSESSMENT_FIELDS = (
    "id",
    "patient_code",
    "assessed_at",
    "assessor_member_code",
    "kind",
    *VITAL_FIELDS,
    "notes",
)
_ASSESSMENT_SELECT = (
    "SELECT a.*, p.code AS patient_code, m.code AS assessor_member_code "
    "FROM assessments a JOIN patients p ON p.id = a.patient_id "
    "LEFT JOIN members m ON m.id = a.assessor_member_id "
)


def list_assessments(conn: sqlite3.Connection, patient_code: str) -> list[dict[str, object]]:
    patient = patients.get_patient(conn, patient_code)
    rows = conn.execute(
        _ASSESSMENT_SELECT + "WHERE a.patient_id = ? ORDER BY a.assessed_at, a.id",
        (records.record_id(patient),),
    ).fetchall()
    return [records.row_dict(row, _ASSESSMENT_FIELDS) for row in rows]


def record_treatment(
    store: Store,
    actor: str,
    *,
    patient_code: str,
    kind: str,
    detail: str = "",
    treated_at: str | None = None,
    provider_member_code: str | None = None,
) -> dict[str, object]:
    clean_kind = require_choice(kind, "kind", vocab.TREATMENT_KINDS)
    clean_detail = optional_text(detail, "detail", max_length=1000)
    if clean_kind == "medication" and not clean_detail:
        raise ValidationError(
            "medication treatments must record what was given in --detail",
            code="missing_field",
        )
    with store.write_transaction():
        patient = _open_patient(store, patient_code)
        when = _care_time(store, patient, treated_at, "treated_at")
        provider_pk = _checked_provider(store, provider_member_code, when, "provider")
        cursor = store.conn.execute(
            "INSERT INTO treatments(patient_id, treated_at, kind, detail, "
            "provider_member_id, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                records.record_id(patient),
                format_datetime(when),
                clean_kind,
                clean_detail,
                provider_pk,
                format_datetime(now_utc()),
            ),
        )
        new_id = int(cursor.lastrowid or 0)
        audit.record(
            store.conn,
            actor,
            "treat",
            "patient",
            records.record_id(patient),
            {"code": patient["code"], "kind": clean_kind},
        )
    row = store.conn.execute(
        "SELECT t.*, p.code AS patient_code, m.code AS provider_member_code "
        "FROM treatments t JOIN patients p ON p.id = t.patient_id "
        "LEFT JOIN members m ON m.id = t.provider_member_id WHERE t.id = ?",
        (new_id,),
    ).fetchone()
    return records.row_dict(
        row,
        ("id", "patient_code", "treated_at", "kind", "detail", "provider_member_code"),
    )


def list_treatments(conn: sqlite3.Connection, patient_code: str) -> list[dict[str, object]]:
    patient = patients.get_patient(conn, patient_code)
    rows = conn.execute(
        "SELECT t.*, p.code AS patient_code, m.code AS provider_member_code "
        "FROM treatments t JOIN patients p ON p.id = t.patient_id "
        "LEFT JOIN members m ON m.id = t.provider_member_id "
        "WHERE t.patient_id = ? ORDER BY t.treated_at, t.id",
        (records.record_id(patient),),
    ).fetchall()
    fields = ("id", "patient_code", "treated_at", "kind", "detail", "provider_member_code")
    return [records.row_dict(row, fields) for row in rows]


def record_handover(
    store: Store,
    actor: str,
    *,
    patient_code: str,
    destination: str,
    receiving_party: str,
    transport_mode: str,
    handed_over_at: str | None = None,
    summary: str = "",
) -> dict[str, object]:
    clean_destination = require_choice(destination, "destination", vocab.HANDOVER_DESTINATIONS)
    clean_party = require_text(receiving_party, "receiving_party", max_length=120)
    clean_mode = require_choice(transport_mode, "transport_mode", vocab.TRANSPORT_MODES)
    clean_summary = optional_text(summary, "summary", max_length=2000)
    with store.write_transaction():
        patient = _open_patient(store, patient_code)
        when = _care_time(store, patient, handed_over_at, "handed_over_at")
        cursor = store.conn.execute(
            "INSERT INTO handovers(patient_id, handed_over_at, destination, "
            "receiving_party, transport_mode, summary, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                records.record_id(patient),
                format_datetime(when),
                clean_destination,
                clean_party,
                clean_mode,
                clean_summary,
                format_datetime(now_utc()),
            ),
        )
        new_id = int(cursor.lastrowid or 0)
        store.conn.execute(
            "UPDATE patients SET status = 'handed_over', updated_at = ? WHERE id = ?",
            (format_datetime(now_utc()), records.record_id(patient)),
        )
        incident = incidents.get_incident(store.conn, str(patient["incident_code"]))
        incidents.record_event(
            store.conn,
            records.record_id(incident),
            actor,
            "patient_handed_over",
            f"patient {patient['code']} to {clean_party} ({clean_destination})",
        )
        audit.record(
            store.conn,
            actor,
            "handover",
            "patient",
            records.record_id(patient),
            {"code": patient["code"], "destination": clean_destination},
        )
    return get_handover(store.conn, new_id)


def get_handover(conn: sqlite3.Connection, handover_id: int) -> dict[str, object]:
    row = conn.execute(
        "SELECT h.*, p.code AS patient_code FROM handovers h "
        "JOIN patients p ON p.id = h.patient_id WHERE h.id = ?",
        (handover_id,),
    ).fetchone()
    fields = (
        "id",
        "patient_code",
        "handed_over_at",
        "destination",
        "receiving_party",
        "transport_mode",
        "summary",
    )
    return records.row_dict(row, fields)


def list_handovers(conn: sqlite3.Connection, patient_code: str) -> list[dict[str, object]]:
    patient = patients.get_patient(conn, patient_code)
    rows = conn.execute(
        "SELECT h.*, p.code AS patient_code FROM handovers h "
        "JOIN patients p ON p.id = h.patient_id "
        "WHERE h.patient_id = ? ORDER BY h.handed_over_at, h.id",
        (records.record_id(patient),),
    ).fetchall()
    fields = (
        "id",
        "patient_code",
        "handed_over_at",
        "destination",
        "receiving_party",
        "transport_mode",
        "summary",
    )
    return [records.row_dict(row, fields) for row in rows]
