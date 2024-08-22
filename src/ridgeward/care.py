"""Patient care records: assessments and the shared care checks.

Treatments live in ``care_treatments`` and handovers in
``care_handovers``; both build on the checks kept here.

Vitals are range-checked against plausible physiology and refused when
outside — never clamped. Care can only be recorded while the patient is
under care or being transported, and a handover closes the care episode.
"""

from __future__ import annotations

from datetime import datetime

from ridgeward import incidents, members, patients, records, timeutil, validation, vocab
from ridgeward.errors import CertificationError, ConflictError, ValidationError
from ridgeward.member_certifications import valid_certification_kinds
from ridgeward.store import Store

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
    when = timeutil.parse_datetime(value, field) if value else timeutil.now_utc()
    if when > timeutil.now_utc():
        raise ValidationError(f"{field} must not be in the future", code="date_in_future")
    incident = incidents.get_incident(store.conn, str(patient["incident_code"]))
    if when < timeutil.parse_stored_datetime(str(incident["reported_at"])):
        raise ValidationError(
            f"{field} must not precede the incident report", code="date_before_report"
        )
    return when


def _checked_provider(
    store: Store, member_code: str | None, when: datetime, role_label: str
) -> int | None:
    if member_code is None:
        return None
    member = members.active_member(store.conn, member_code, "member")
    held = valid_certification_kinds(
        store.conn, records.record_id(member), when.date()
    )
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
    clean_kind = validation.require_choice(kind, "kind", vocab.ASSESSMENT_KINDS)
    unknown = sorted(set(vitals) - set(VITAL_FIELDS))
    if unknown:
        raise ValidationError(f"unknown vital field(s): {', '.join(unknown)}", code="unknown_field")
    clean_vitals: dict[str, int | None] = {}
    for field in VITAL_FIELDS:
        low, high = vocab.VITAL_RANGES[field]
        clean_vitals[field] = validation.optional_int(
            vitals.get(field), field, minimum=low, maximum=high
        )
    if all(value is None for value in clean_vitals.values()):
        raise ValidationError("an assessment must record at least one vital sign", code="no_vitals")
    systolic = clean_vitals["systolic_bp"]
    diastolic = clean_vitals["diastolic_bp"]
    if systolic is not None and diastolic is not None and diastolic >= systolic:
        raise ValidationError(
            f"diastolic_bp ({diastolic}) must be below systolic_bp ({systolic})", code="bp_inverted"
        )
    clean_notes = validation.optional_text(notes, "notes", max_length=1000)
    with store.write_transaction():
        patient = _open_patient(store, patient_code)
        when = _care_time(store, patient, assessed_at, "assessed_at")
        assessor_pk = _checked_provider(store, assessor_member_code, when, "assessor")
        columns = ", ".join(VITAL_FIELDS)
        placeholders = ", ".join("?" for _ in VITAL_FIELDS)
        new_id = store.insert_audited(
            actor,
            "assess",
            "patient",
            f"INSERT INTO assessments(patient_id, assessed_at, assessor_member_id, kind, "
            f"{columns}, notes, created_at) VALUES (?, ?, ?, ?, {placeholders}, ?, ?)",
            (
                records.record_id(patient),
                timeutil.format_datetime(when),
                assessor_pk,
                clean_kind,
                *(clean_vitals[field] for field in VITAL_FIELDS),
                clean_notes,
                timeutil.now_stamp(),
            ),
            {"code": patient["code"], "kind": clean_kind},
            entity_id=records.record_id(patient),
        )
    return get_assessment(store.conn, new_id)


def get_assessment(conn: records.Connection, assessment_id: int) -> dict[str, object]:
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


def list_assessments(conn: records.Connection, patient_code: str) -> list[dict[str, object]]:
    patient = patients.get_patient(conn, patient_code)
    return records.list_rows(
        conn,
        _ASSESSMENT_SELECT + "WHERE a.patient_id = ? ORDER BY a.assessed_at, a.id",
        (records.record_id(patient),),
        _ASSESSMENT_FIELDS,
    )
