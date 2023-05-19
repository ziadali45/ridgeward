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


def _incident_dict(row: records.Row) -> dict[str, object]:
    return records.row_dict(
        row,
        (
            "id",
            "code",
            "zone_code",
            "title",
            "severity",
            "status",
            "mechanism",
            "patient_count",
            "lead_member_code",
            "reported_at",
            "resolved_at",
            "description",
        ),
    )


def get_incident(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _INCIDENT_SELECT + "WHERE i.code = ?", code, "incident", "incident_not_found"
    )
    return _incident_dict(row)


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


def timeline_summary(
    conn: records.Connection, code: str, *, gap_threshold_minutes: int = 60
) -> dict[str, object]:
    """Export-shaped timeline: exact offsets, gaps, and quiet periods.

    Offsets are whole minutes from ``reported_at`` (truncated toward
    zero for sub-minute stamps, never rounded up), so a reviewer can
    replay the incident without re-deriving times from raw stamps.
    A quiet period is a gap strictly over the threshold; the report
    answers negative while any exists.
    """
    threshold = validation.require_int(
        gap_threshold_minutes, "gap_threshold_minutes", minimum=1, maximum=10080
    )
    incident = get_incident(conn, code)
    reported = timeutil.parse_stored_datetime(str(incident["reported_at"]))
    events: list[dict[str, object]] = []
    by_kind: dict[str, int] = {}
    actors: set[str] = set()
    previous: datetime | None = None
    longest_gap = 0
    quiet_periods = 0
    for raw in timeline(conn, code):
        moment = timeutil.parse_stored_datetime(str(raw["at"]))
        gap = int((moment - previous).total_seconds() // 60) if previous else 0
        longest_gap = max(longest_gap, gap)
        quiet_periods += 1 if previous is not None and gap > threshold else 0
        by_kind[str(raw["kind"])] = by_kind.get(str(raw["kind"]), 0) + 1
        actors.add(str(raw["actor"]))
        events.append(
            {
                **raw,
                "minutes_from_report": int((moment - reported).total_seconds() // 60),
                "gap_from_previous_minutes": gap,
            }
        )
        previous = moment
    resolved = incident["resolved_at"]
    end = (
        timeutil.parse_stored_datetime(str(resolved))
        if resolved
        else (previous if previous is not None else reported)
    )
    return {
        "incident_code": incident["code"],
        "status": incident["status"],
        "severity": incident["severity"],
        "reported_at": incident["reported_at"],
        "resolved_at": resolved,
        "duration_minutes": int((end - reported).total_seconds() // 60),
        "event_count": len(events),
        "events_by_kind": dict(sorted(by_kind.items())),
        "actors": sorted(actors),
        "longest_gap_minutes": longest_gap,
        "gap_threshold_minutes": threshold,
        "quiet_periods": quiet_periods,
        "events": events,
    }


def incident_ageing(
    conn: records.Connection,
    *,
    as_of: str | None = None,
    stale_after_minutes: int = 240,
) -> dict[str, object]:
    """Open incidents by exact age, oldest first, with stale flagging.

    Age is whole minutes from ``reported_at`` to ``as_of``; an
    incident reported after ``as_of`` is refused rather than shown
    with a negative age, because that answer would be fiction.
    Buckets are under an hour, 1-4 hours, 4-24 hours, and over a
    day. Stale means age at or over the threshold (default 4h).
    """
    threshold = validation.require_int(
        stale_after_minutes, "stale_after_minutes", minimum=1, maximum=10080
    )
    moment = timeutil.parse_datetime(as_of, "as_of") if as_of else timeutil.now_utc()
    open_rows = conn.execute(
        _INCIDENT_SELECT
        + "WHERE i.status NOT IN ('resolved', 'cancelled') ORDER BY i.reported_at, i.code"
    ).fetchall()
    ageing: list[dict[str, object]] = []
    buckets = {"under_1h": 0, "1_to_4h": 0, "4_to_24h": 0, "over_24h": 0}
    by_severity: dict[str, int] = {}
    stale_count = 0
    for row in open_rows:
        entry = _incident_dict(row)
        reported = timeutil.parse_stored_datetime(str(entry["reported_at"]))
        if reported > moment:
            raise ValidationError(
                f"incident {entry['code']} was reported after as_of", code="date_before_report"
            )
        age = int((moment - reported).total_seconds() // 60)
        bucket = (
            "under_1h"
            if age < 60
            else "1_to_4h"
            if age < 240
            else "4_to_24h"
            if age < 1440
            else "over_24h"
        )
        buckets[bucket] += 1
        by_severity[str(entry["severity"])] = by_severity.get(str(entry["severity"]), 0) + 1
        stale = age >= threshold
        stale_count += 1 if stale else 0
        ageing.append(
            {
                "incident_code": entry["code"],
                "severity": entry["severity"],
                "status": entry["status"],
                "zone_code": entry["zone_code"],
                "lead_member_code": entry["lead_member_code"],
                "reported_at": entry["reported_at"],
                "age_minutes": age,
                "bucket": bucket,
                "stale": stale,
                "without_lead": entry["lead_member_code"] is None,
            }
        )
    ageing.sort(key=lambda item: (-int(str(item["age_minutes"])), str(item["incident_code"])))
    return {
        "as_of": timeutil.format_datetime(moment),
        "stale_after_minutes": threshold,
        "open_count": len(ageing),
        "stale_count": stale_count,
        "without_lead_count": sum(1 for item in ageing if item["without_lead"]),
        "buckets": buckets,
        "open_by_severity": dict(sorted(by_severity.items())),
        "oldest_age_minutes": ageing[0]["age_minutes"] if ageing else None,
        "incidents": ageing,
    }
