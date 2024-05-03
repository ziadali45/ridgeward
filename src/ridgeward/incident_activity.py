"""Incident activity: lead, notes, listing, timeline.

Split from incidents: reporting and advancing the state
machine stay there; who leads, what was noted, and reading
the case back live here.
"""

from __future__ import annotations

from ridgeward import members, records, timeutil, validation, vocab, zones
from ridgeward.errors import ConflictError
from ridgeward.incidents import _INCIDENT_SELECT, _add_event, _incident_dict, get_incident
from ridgeward.store import Store


def assign_lead(store: Store, actor: str, code: str, member_code: str) -> dict[str, object]:
    with store.write_transaction():
        incident = get_incident(store.conn, code)
        if incident["status"] in ("resolved", "cancelled"):
            raise ConflictError(
                f"incident {incident['code']} is {incident['status']} and takes no lead",
                code="incident_terminal",
            )
        member = members.active_member(store.conn, member_code, "member")
        store.conn.execute(
            "UPDATE incidents SET lead_member_id = ?, updated_at = ? WHERE id = ?",
            (member["id"], timeutil.now_stamp(), incident["id"]),
        )
        _add_event(
            store.conn,
            records.record_id(incident),
            actor,
            "lead_assigned",
            f"lead: {member['code']}",
        )
        store.audit(
            actor,
            "assign_lead",
            "incident",
            records.record_id(incident),
            {"code": incident["code"], "member": member["code"]},
        )
    return get_incident(store.conn, code)

def add_note(store: Store, actor: str, code: str, note: str) -> dict[str, object]:
    clean_note = validation.require_text(note, "note", max_length=1000)
    with store.write_transaction():
        incident = get_incident(store.conn, code)
        _add_event(store.conn, records.record_id(incident), actor, "note", clean_note)
        store.audit(
            actor, "note", "incident", records.record_id(incident), {"code": incident["code"]}
        )
    return get_incident(store.conn, code)

def list_incidents(
    conn: records.Connection,
    *,
    status: str | None = None,
    severity: str | None = None,
    zone_code: str | None = None,
    limit: int = 500,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.INCIDENT_STATUSES)
    clean_severity = validation.optional_choice(severity, "severity", vocab.INCIDENT_SEVERITIES)
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    rows = conn.execute(
        _INCIDENT_SELECT + "WHERE (? IS NULL OR i.status = ?) AND (? IS NULL OR i.severity = ?) "
        "AND (? IS NULL OR i.zone_id = ?) ORDER BY i.reported_at DESC, i.code LIMIT ?",
        (clean_status, clean_status, clean_severity, clean_severity, zone_pk, zone_pk, limit),
    ).fetchall()
    return [_incident_dict(row) for row in rows]

def timeline(conn: records.Connection, code: str) -> list[dict[str, object]]:
    incident = get_incident(conn, code)
    rows = conn.execute(
        "SELECT id, at, kind, actor, note FROM incident_events "
        "WHERE incident_id = ? ORDER BY at, id",
        (incident["id"],),
    ).fetchall()
    return [dict(row) for row in rows]
