"""Incidents and rescue cases, driven by an explicit state machine."""

from __future__ import annotations

from datetime import datetime

from ridgeward import members, records, timeutil, validation, vocab, zones
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_INCIDENT_SELECT = (
    "SELECT i.*, z.code AS zone_code, m.code AS lead_member_code "
    "FROM incidents i LEFT JOIN zones z ON z.id = i.zone_id "
    "LEFT JOIN members m ON m.id = i.lead_member_id "
)


_INCIDENT_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code zone_code title severity status mechanism patient_count "
    "lead_member_code reported_at resolved_at description"
)
_incident_dict = records.row_mapper(_INCIDENT_FIELDS)


get_incident = records.code_getter(
    _INCIDENT_SELECT + "WHERE i.code = ?", _INCIDENT_FIELDS, "incident", "incident_not_found"
)


def require_open_incident(conn: records.Connection, code: str, takes: str) -> dict[str, object]:
    """An incident still taking work, or the terminal refusal.

    Command posts, dispatch, mutual aid, and patients all hang off
    an open incident; a resolved or cancelled one refuses each
    with the same wording and ``incident_terminal`` code.
    """
    incident = get_incident(conn, code)
    if incident["status"] in ("resolved", "cancelled"):
        raise ConflictError(
            f"incident {incident['code']} is {incident['status']} and takes no {takes}",
            code="incident_terminal",
        )
    return incident


def incident_id(conn: records.Connection, code: str | None) -> int | None:
    """The incident id for an optional code, refusing unknown codes."""
    if not code:
        return None
    return records.record_id(get_incident(conn, code))


def report_incident(
    store: Store,
    actor: str,
    *,
    code: str,
    title: str,
    severity: str,
    reported_at: str | None = None,
    zone_code: str | None = None,
    mechanism: str = "other",
    patient_count: int = 1,
    lead_member_code: str | None = None,
    description: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "incident code")
    clean_title = validation.require_text(title, "title", max_length=160)
    clean_severity = validation.require_choice(severity, "severity", vocab.INCIDENT_SEVERITIES)
    clean_mechanism = validation.require_choice(mechanism, "mechanism", vocab.INCIDENT_MECHANISMS)
    clean_patients = validation.require_int(patient_count, "patient_count", minimum=0, maximum=500)
    reported = (
        timeutil.parse_datetime(reported_at, "reported_at") if reported_at else timeutil.now_utc()
    )
    if reported > timeutil.now_utc():
        raise ValidationError("reported_at must not be in the future", code="date_in_future")
    clean_description = validation.optional_text(description, "description", max_length=2000)
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code) if zone_code else None
        lead_pk = members.member_id(store.conn, lead_member_code) if lead_member_code else None
        records.ensure_code_available(
            store.conn, "incidents", clean_code, "incident", "duplicate_incident_code"
        )
        new_id = records.insert(
            store.conn,
            "INSERT INTO incidents(code, zone_id, title, severity, status, mechanism, "
            "patient_count, lead_member_id, reported_at, description, created_at, "
            "updated_at) VALUES (?, ?, ?, ?, 'reported', ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                zone_pk,
                clean_title,
                clean_severity,
                clean_mechanism,
                clean_patients,
                lead_pk,
                timeutil.format_datetime(reported),
                clean_description,
                stamp,
                stamp,
            ),
        )
        _add_event(store.conn, new_id, actor, "reported", clean_title, at=reported)
        store.audit(
            actor, "create", "incident", new_id, {"code": clean_code, "severity": clean_severity}
        )
    return get_incident(store.conn, clean_code)


def _add_event(
    conn: records.Connection,
    incident_id: int,
    actor: str,
    kind: str,
    note: str,
    *,
    at: datetime | None = None,
) -> None:
    stamp = timeutil.format_datetime(at) if at is not None else timeutil.now_stamp()
    conn.execute(
        "INSERT INTO incident_events(incident_id, at, kind, actor, note) VALUES (?, ?, ?, ?, ?)",
        (incident_id, stamp, kind, actor, note),
    )


def record_event(
    conn: records.Connection, incident_id: int, actor: str, kind: str, note: str
) -> None:
    """Append a timeline event from another domain area (dispatch, care).

    Callers must already hold the write transaction; the event lands or
    rolls back with the change that caused it.
    """
    _add_event(conn, incident_id, actor, kind, note)


def advance_incident(
    store: Store, actor: str, code: str, new_status: str, *, at: str | None = None, note: str = ""
) -> dict[str, object]:
    clean_status = validation.require_choice(new_status, "status", vocab.INCIDENT_STATUSES)
    clean_note = validation.optional_text(note, "note", max_length=1000)
    when = timeutil.parse_datetime(at, "at") if at else timeutil.now_utc()
    with store.write_transaction():
        incident = get_incident(store.conn, code)
        current = str(incident["status"])
        records.require_transition(
            vocab.INCIDENT_TRANSITIONS, current, clean_status, "incident", str(incident["code"])
        )
        reported = timeutil.parse_stored_datetime(str(incident["reported_at"]))
        if when < reported:
            raise ValidationError(
                "transition time must not precede reported_at", code="date_before_report"
            )
        if clean_status == "dispatched" and incident["lead_member_code"] is None:
            raise ConflictError(
                f"incident {incident['code']} needs a lead member before dispatch",
                code="lead_required",
            )
        resolved_at = timeutil.format_datetime(when) if clean_status == "resolved" else None
        store.conn.execute(
            "UPDATE incidents SET status = ?, resolved_at = COALESCE(?, resolved_at), "
            "updated_at = ? WHERE id = ?",
            (clean_status, resolved_at, timeutil.now_stamp(), incident["id"]),
        )
        _add_event(
            store.conn, records.record_id(incident), actor, clean_status, clean_note, at=when
        )
        store.audit(
            actor,
            "status",
            "incident",
            records.record_id(incident),
            {"code": incident["code"], "from": current, "to": clean_status},
        )
    return get_incident(store.conn, code)
