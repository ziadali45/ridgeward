"""Patient treatments: recording and listing care given.

Split from ``care``, which keeps assessments and the shared
open-patient, care-time, and provider checks. Care can only
be recorded while the patient is under care or being
transported, by a provider whose certification covers the
treatment, at a time inside the care episode; the treatment
list is the episode's record of what was actually done.
"""

from __future__ import annotations

from ridgeward import patients, records, timeutil, validation, vocab
from ridgeward.care import _care_time, _checked_provider, _open_patient
from ridgeward.errors import ValidationError
from ridgeward.store import Store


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
    clean_kind = validation.require_choice(kind, "kind", vocab.TREATMENT_KINDS)
    clean_detail = validation.optional_text(detail, "detail", max_length=1000)
    if clean_kind == "medication" and not clean_detail:
        raise ValidationError(
            "medication treatments must record what was given in --detail", code="missing_field"
        )
    with store.write_transaction():
        patient = _open_patient(store, patient_code)
        when = _care_time(store, patient, treated_at, "treated_at")
        provider_pk = _checked_provider(store, provider_member_code, when, "provider")
        new_id = store.insert_audited(
            actor,
            "treat",
            "patient",
            "INSERT INTO treatments(patient_id, treated_at, kind, detail, "
            "provider_member_id, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                records.record_id(patient),
                timeutil.format_datetime(when),
                clean_kind,
                clean_detail,
                provider_pk,
                timeutil.now_stamp(),
            ),
            {"code": patient["code"], "kind": clean_kind},
            entity_id=records.record_id(patient),
        )
    row = store.conn.execute(
        "SELECT t.*, p.code AS patient_code, m.code AS provider_member_code "
        "FROM treatments t JOIN patients p ON p.id = t.patient_id "
        "LEFT JOIN members m ON m.id = t.provider_member_id WHERE t.id = ?",
        (new_id,),
    ).fetchone()
    return records.row_dict(
        row, ("id", "patient_code", "treated_at", "kind", "detail", "provider_member_code")
    )


def list_treatments(conn: records.Connection, patient_code: str) -> list[dict[str, object]]:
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
