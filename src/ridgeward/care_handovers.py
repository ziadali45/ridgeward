"""Patient handovers: closing the care episode.

Split from care, which keeps assessments and treatments. A
handover records destination, receiving party, and transport
mode for a patient under care or being transported, and
closes the episode; listing reads handovers back per patient
in the order they were handed over.
"""

from __future__ import annotations

from ridgeward import incidents, patients, records, timeutil, validation, vocab
from ridgeward.care import _care_time, _open_patient
from ridgeward.store import Store

_HANDOVER_FIELDS: tuple[str, ...] = records.field_tuple(
    "id patient_code handed_over_at destination receiving_party transport_mode summary"
)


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
    clean_destination = validation.require_choice(
        destination, "destination", vocab.HANDOVER_DESTINATIONS
    )
    clean_party = validation.require_text(receiving_party, "receiving_party", max_length=120)
    clean_mode = validation.require_choice(transport_mode, "transport_mode", vocab.TRANSPORT_MODES)
    clean_summary = validation.optional_text(summary, "summary", max_length=2000)
    with store.write_transaction():
        patient = _open_patient(store, patient_code)
        when = _care_time(store, patient, handed_over_at, "handed_over_at")
        new_id = records.insert(
            store.conn,
            "INSERT INTO handovers(patient_id, handed_over_at, destination, "
            "receiving_party, transport_mode, summary, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                records.record_id(patient),
                timeutil.format_datetime(when),
                clean_destination,
                clean_party,
                clean_mode,
                clean_summary,
                timeutil.now_stamp(),
            ),
        )
        store.conn.execute(
            "UPDATE patients SET status = 'handed_over', updated_at = ? WHERE id = ?",
            (timeutil.now_stamp(), records.record_id(patient)),
        )
        incident = incidents.get_incident(store.conn, str(patient["incident_code"]))
        incidents.record_event(
            store.conn,
            records.record_id(incident),
            actor,
            "patient_handed_over",
            f"patient {patient['code']} to {clean_party} ({clean_destination})",
        )
        store.audit(
            actor,
            "handover",
            "patient",
            records.record_id(patient),
            {"code": patient["code"], "destination": clean_destination},
        )
    return get_handover(store.conn, new_id)


def get_handover(conn: records.Connection, handover_id: int) -> dict[str, object]:
    row = conn.execute(
        "SELECT h.*, p.code AS patient_code FROM handovers h "
        "JOIN patients p ON p.id = h.patient_id WHERE h.id = ?",
        (handover_id,),
    ).fetchone()
    return records.row_dict(row, _HANDOVER_FIELDS)


def list_handovers(conn: records.Connection, patient_code: str) -> list[dict[str, object]]:
    patient = patients.get_patient(conn, patient_code)
    rows = conn.execute(
        "SELECT h.*, p.code AS patient_code FROM handovers h "
        "JOIN patients p ON p.id = h.patient_id "
        "WHERE h.patient_id = ? ORDER BY h.handed_over_at, h.id",
        (records.record_id(patient),),
    ).fetchall()
    return [records.row_dict(row, _HANDOVER_FIELDS) for row in rows]
