"""Lift evacuation plans, events, and per-chair evacuee accounting.

An evacuation is complete only when every chair on the line has been
accounted for, occupied or empty. Each chair is recorded once; the
event counters move in the same transaction as the batch that caused
them, so progress can never drift from the chair log.
"""

from __future__ import annotations

import sqlite3

from ridgeward import audit, evacplans, incidents, members, records, vocab
from ridgeward.errors import CertificationError, ConflictError, DuplicateError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_datetime, now_utc, parse_datetime, parse_stored_datetime
from ridgeward.validation import (
    optional_text,
    require_choice,
    require_code,
    require_int,
)

_EVENT_SELECT = (
    "SELECT e.*, p.code AS plan_code, p.chair_count, p.seats_per_chair, "
    "z.code AS zone_code, lead.code AS lead_member_code, i.code AS incident_code "
    "FROM evacuation_events e JOIN evacuation_plans p ON p.id = e.plan_id "
    "JOIN zones z ON z.id = p.zone_id JOIN members lead ON lead.id = e.lead_member_id "
    "LEFT JOIN incidents i ON i.id = e.incident_id "
)


def _event_dict(row: sqlite3.Row) -> dict[str, object]:
    fields = (
        "id",
        "code",
        "plan_code",
        "zone_code",
        "incident_code",
        "lead_member_code",
        "status",
        "started_at",
        "completed_at",
        "chair_count",
        "seats_per_chair",
        "chairs_cleared",
        "evacuees_lowered",
        "notes",
    )
    result = records.row_dict(row, fields)
    total = int(str(result["chair_count"]))
    cleared = int(str(result["chairs_cleared"]))
    result["chairs_remaining"] = total - cleared
    result["progress_percent"] = round(100.0 * cleared / total, 1) if total else 100.0
    result["max_evacuees"] = total * int(str(result["seats_per_chair"]))
    return result


def get_event(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _EVENT_SELECT + "WHERE e.code = ?", code, "evacuation event", "evac_event_not_found"
    )
    return _event_dict(row)


def start_event(
    store: Store,
    actor: str,
    *,
    code: str,
    plan_code: str,
    lead_member_code: str,
    incident_code: str | None = None,
    started_at: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "evacuation event code")
    started = parse_datetime(started_at, "started_at") if started_at else now_utc()
    if started > now_utc():
        raise ValidationError("started_at must not be in the future", code="date_in_future")
    clean_notes = optional_text(notes, "notes")
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        plan = evacplans.get_plan(store.conn, plan_code)
        if plan["status"] != "active":
            raise ConflictError(
                f"evacuation plan {plan['code']} is {plan['status']}", code="plan_retired"
            )
        lead = members.get_member(store.conn, lead_member_code)
        if lead["status"] != "active":
            raise ConflictError(
                f"member {lead['code']} is {lead['status']}, not active",
                code="member_not_active",
            )
        held = members.valid_certification_kinds(
            store.conn, records.record_id(lead), started.date()
        )
        if "lift_evacuation" not in held:
            raise CertificationError(
                f"evacuation lead {lead['code']} lacks valid lift_evacuation "
                f"certification on {started.date().isoformat()}"
            )
        incident_pk = (
            records.record_id(incidents.get_incident(store.conn, incident_code))
            if incident_code
            else None
        )
        records.ensure_code_available(
            store.conn,
            "evacuation_events",
            clean_code,
            "evacuation event",
            "duplicate_evac_event_code",
        )
        running = store.conn.execute(
            "SELECT code FROM evacuation_events WHERE plan_id = ? AND status = 'in_progress'",
            (records.record_id(plan),),
        ).fetchone()
        if running is not None:
            raise ConflictError(
                f"plan {plan['code']} already has evacuation {running['code']} in progress",
                code="evacuation_in_progress",
            )
        cursor = store.conn.execute(
            "INSERT INTO evacuation_events(code, plan_id, incident_id, lead_member_id, "
            "status, started_at, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'in_progress', ?, ?, ?, ?)",
            (
                clean_code,
                records.record_id(plan),
                incident_pk,
                records.record_id(lead),
                format_datetime(started),
                clean_notes,
                stamp,
                stamp,
            ),
        )
        audit.record(
            store.conn,
            actor,
            "start",
            "evacuation_event",
            int(cursor.lastrowid or 0),
            {"code": clean_code, "plan": plan["code"], "lead": lead["code"]},
        )
    return get_event(store.conn, clean_code)


def record_batch(
    store: Store,
    actor: str,
    *,
    event_code: str,
    chair_number: int,
    evacuees: int,
    lowered_at: str | None = None,
    note: str = "",
) -> dict[str, object]:
    clean_chair = require_int(chair_number, "chair_number", minimum=1, maximum=1000)
    clean_evacuees = require_int(evacuees, "evacuees", minimum=0, maximum=12)
    when = parse_datetime(lowered_at, "lowered_at") if lowered_at else now_utc()
    clean_note = optional_text(note, "note", max_length=500)
    with store.write_transaction():
        event = get_event(store.conn, event_code)
        if event["status"] != "in_progress":
            raise ConflictError(
                f"evacuation {event['code']} is {event['status']} and takes no batches",
                code="evacuation_closed",
            )
        if clean_chair > int(str(event["chair_count"])):
            raise ValidationError(
                f"chair_number {clean_chair} exceeds the {event['chair_count']} chairs "
                f"on plan {event['plan_code']}",
                code="out_of_range",
            )
        if clean_evacuees > int(str(event["seats_per_chair"])):
            raise ValidationError(
                f"evacuees {clean_evacuees} exceeds {event['seats_per_chair']} seats per chair",
                code="out_of_range",
            )
        if when < parse_stored_datetime(str(event["started_at"])):
            raise ValidationError(
                "lowered_at must not precede the evacuation start", code="date_before_report"
            )
        duplicate = store.conn.execute(
            "SELECT id FROM evacuation_batches WHERE event_id = ? AND chair_number = ?",
            (records.record_id(event), clean_chair),
        ).fetchone()
        if duplicate is not None:
            raise DuplicateError(
                f"chair {clean_chair} is already accounted for in evacuation {event['code']}",
                code="duplicate_chair",
            )
        cursor = store.conn.execute(
            "INSERT INTO evacuation_batches(event_id, chair_number, evacuees, lowered_at, "
            "recorded_by, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                records.record_id(event),
                clean_chair,
                clean_evacuees,
                format_datetime(when),
                actor,
                clean_note,
                format_datetime(now_utc()),
            ),
        )
        new_id = int(cursor.lastrowid or 0)
        store.conn.execute(
            "UPDATE evacuation_events SET chairs_cleared = chairs_cleared + 1, "
            "evacuees_lowered = evacuees_lowered + ?, updated_at = ? WHERE id = ?",
            (clean_evacuees, format_datetime(now_utc()), records.record_id(event)),
        )
        audit.record(
            store.conn,
            actor,
            "batch",
            "evacuation_event",
            records.record_id(event),
            {"code": event["code"], "chair": clean_chair, "evacuees": clean_evacuees},
        )
    row = store.conn.execute(
        "SELECT b.*, e.code AS event_code FROM evacuation_batches b "
        "JOIN evacuation_events e ON e.id = b.event_id WHERE b.id = ?",
        (new_id,),
    ).fetchone()
    batch = records.row_dict(
        row, ("id", "event_code", "chair_number", "evacuees", "lowered_at", "recorded_by", "note")
    )
    batch["event"] = get_event(store.conn, event_code)
    return batch


def advance_event(
    store: Store,
    actor: str,
    code: str,
    new_status: str,
    *,
    at: str | None = None,
    note: str = "",
) -> dict[str, object]:
    clean_status = require_choice(new_status, "status", vocab.EVAC_EVENT_STATUSES)
    clean_note = optional_text(note, "note", max_length=1000)
    when = parse_datetime(at, "at") if at else now_utc()
    with store.write_transaction():
        event = get_event(store.conn, code)
        current = str(event["status"])
        records.require_transition(
            vocab.EVAC_EVENT_TRANSITIONS, current, clean_status, "evacuation", str(event["code"])
        )
        if when < parse_stored_datetime(str(event["started_at"])):
            raise ValidationError(
                "completion time must not precede the evacuation start",
                code="date_before_report",
            )
        if clean_status == "completed" and int(str(event["chairs_remaining"])) > 0:
            raise ConflictError(
                f"evacuation {event['code']} still has {event['chairs_remaining']} "
                f"of {event['chair_count']} chairs unaccounted for",
                code="chairs_remaining",
            )
        if clean_status == "cancelled" and not clean_note:
            raise ValidationError("cancelling an evacuation requires --note", code="missing_field")
        notes = event["notes"]
        if clean_note:
            notes = f"{notes}\n{clean_note}".strip() if notes else clean_note
        store.conn.execute(
            "UPDATE evacuation_events SET status = ?, completed_at = ?, notes = ?, "
            "updated_at = ? WHERE id = ?",
            (
                clean_status,
                format_datetime(when),
                notes,
                format_datetime(now_utc()),
                records.record_id(event),
            ),
        )
        audit.record(
            store.conn,
            actor,
            "status",
            "evacuation_event",
            records.record_id(event),
            {"code": event["code"], "from": current, "to": clean_status},
        )
    return get_event(store.conn, code)


def list_events(conn: sqlite3.Connection, *, status: str | None = None) -> list[dict[str, object]]:
    clean_status = require_choice(status, "status", vocab.EVAC_EVENT_STATUSES) if status else None
    rows = conn.execute(
        _EVENT_SELECT + "WHERE (? IS NULL OR e.status = ?) ORDER BY e.started_at, e.code",
        (clean_status, clean_status),
    ).fetchall()
    return [_event_dict(row) for row in rows]


def evac_summary(conn: sqlite3.Connection) -> dict[str, object]:
    by_status = conn.execute(
        "SELECT status, COUNT(*) AS n FROM evacuation_events GROUP BY status ORDER BY status"
    ).fetchall()
    totals = conn.execute(
        "SELECT COALESCE(SUM(evacuees_lowered), 0) AS evacuees, "
        "COALESCE(SUM(chairs_cleared), 0) AS chairs FROM evacuation_events"
    ).fetchone()
    return {
        "events_by_status": {row["status"]: row["n"] for row in by_status},
        "total_evacuees_lowered": totals["evacuees"],
        "total_chairs_cleared": totals["chairs"],
    }
