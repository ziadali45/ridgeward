"""Incident debriefs: scheduling, attendance, lessons, and closing.

A debrief reviews one resolved or cancelled incident. The facilitator
must be an active member who did not lead the incident, so the review
is independent of the decisions under it. Attendees are seated while
the debrief is scheduled or held; lessons are recorded only while it
is held, when the room has actually met. Closing is gated: a summary,
a quorum including the facilitator, and either a recorded lesson or
an explicit statement that there were none. Follow-up actions live
in :mod:`ridgeward.debrief_actions`.
"""

from __future__ import annotations

import sqlite3

from ridgeward import incidents, members, records, timeutil, validation, vocab_debrief
from ridgeward.errors import ConflictError, DuplicateError, ValidationError
from ridgeward.store import Store

_DEBRIEF_SELECT = (
    "SELECT d.*, i.code AS incident_code, i.severity AS incident_severity, "
    "i.status AS incident_status, f.code AS facilitator_code, "
    "(SELECT COUNT(*) FROM debrief_attendees a WHERE a.debrief_id = d.id) "
    "AS attendee_count, "
    "(SELECT COUNT(*) FROM debrief_attendees a WHERE a.debrief_id = d.id "
    "AND a.attended = 1) AS attended_count, "
    "(SELECT COUNT(*) FROM debrief_lessons l WHERE l.debrief_id = d.id) "
    "AS lesson_count, "
    "(SELECT COUNT(*) FROM debrief_actions x WHERE x.debrief_id = d.id) "
    "AS action_count, "
    "(SELECT COUNT(*) FROM debrief_actions x WHERE x.debrief_id = d.id "
    "AND x.status IN ('open', 'in_progress')) AS open_action_count "
    "FROM debriefs d JOIN incidents i ON i.id = d.incident_id "
    "JOIN members f ON f.id = d.facilitator_id "
)
_DEBRIEF_FIELDS = (
    "id",
    "code",
    "incident_code",
    "incident_severity",
    "incident_status",
    "facilitator_code",
    "scheduled_at",
    "status",
    "summary",
    "no_lessons_statement",
    "held_at",
    "closed_at",
    "cancelled_at",
    "cancel_reason",
    "attendee_count",
    "attended_count",
    "lesson_count",
    "action_count",
    "open_action_count",
)
_ATTENDEE_SELECT = (
    "SELECT a.id, d.code AS debrief_code, m.code AS member_code, "
    "m.name AS member_name, a.role, a.attended "
    "FROM debrief_attendees a JOIN debriefs d ON d.id = a.debrief_id "
    "JOIN members m ON m.id = a.member_id "
)
_ATTENDEE_FIELDS = ("id", "debrief_code", "member_code", "member_name", "role", "attended")


def get_debrief(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _DEBRIEF_SELECT + "WHERE d.code = ?", code, "debrief", "debrief_not_found"
    )
    return records.row_dict(row, _DEBRIEF_FIELDS)


def _active_member(conn: sqlite3.Connection, code: str, label: str) -> dict[str, object]:
    member = members.get_member(conn, code)
    if member["status"] != "active":
        raise ConflictError(
            f"{label} {member['code']} is {member['status']}, not active",
            code="member_not_active",
        )
    return member


def create_debrief(
    store: Store,
    actor: str,
    *,
    code: str,
    incident_code: str,
    facilitator_code: str,
    scheduled_at: str,
) -> dict[str, object]:
    clean_code = validation.require_code(code, "debrief code")
    when = timeutil.parse_datetime(scheduled_at, "scheduled_at")
    with store.write_transaction():
        incident = incidents.get_incident(store.conn, incident_code)
        if incident["status"] not in vocab_debrief.DEBRIEFABLE_INCIDENT_STATUSES:
            raise ConflictError(
                f"incident {incident['code']} is {incident['status']}; only resolved "
                "or cancelled incidents can be debriefed",
                code="incident_not_debriefable",
            )
        facilitator = _active_member(store.conn, facilitator_code, "facilitator")
        if incident["lead_member_code"] == facilitator["code"]:
            raise ConflictError(
                f"facilitator {facilitator['code']} led incident {incident['code']}; "
                "the debrief facilitator must be independent of the incident lead",
                code="facilitator_is_incident_lead",
            )
        records.ensure_code_available(
            store.conn, "debriefs", clean_code, "debrief", "duplicate_debrief_code"
        )
        existing = store.conn.execute(
            "SELECT code FROM debriefs WHERE incident_id = ? AND status != 'cancelled'",
            (incident["id"],),
        ).fetchone()
        if existing is not None:
            raise DuplicateError(
                f"incident {incident['code']} already has debrief {existing['code']}",
                code="duplicate_debrief_for_incident",
            )
        store.insert_audited(
            actor,
            "create",
            "debrief",
            "INSERT INTO debriefs(code, incident_id, facilitator_id, scheduled_at, "
            "status, created_at, updated_at) VALUES (?, ?, ?, ?, 'scheduled', ?, ?)",
            (
                clean_code,
                incident["id"],
                facilitator["id"],
                timeutil.format_datetime(when),
                timeutil.now_stamp(),
                timeutil.now_stamp(),
            ),
            {
                "code": clean_code,
                "incident": incident["code"],
                "facilitator": facilitator["code"],
            },
        )
    return get_debrief(store.conn, clean_code)


def list_debriefs(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    incident_code: str | None = None,
    facilitator_code: str | None = None,
    overdue_only: bool = False,
    as_of: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab_debrief.DEBRIEF_STATUSES)
    incident_pk = (
        records.record_id(incidents.get_incident(conn, incident_code)) if incident_code else None
    )
    facilitator_pk = members.member_id(conn, facilitator_code) if facilitator_code else None
    when = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    rows = conn.execute(
        _DEBRIEF_SELECT + "WHERE (? IS NULL OR d.status = ?) AND (? IS NULL OR d.incident_id = ?) "
        "AND (? IS NULL OR d.facilitator_id = ?) "
        "ORDER BY d.scheduled_at, d.code",
        (clean_status, clean_status, incident_pk, incident_pk, facilitator_pk, facilitator_pk),
    ).fetchall()
    found = []
    for row in rows:
        debrief = records.row_dict(row, _DEBRIEF_FIELDS)
        scheduled_day = timeutil.parse_stored_datetime(str(debrief["scheduled_at"])).date()
        debrief["overdue"] = debrief["status"] == "scheduled" and scheduled_day < when
        if overdue_only and not debrief["overdue"]:
            continue
        found.append(debrief)
    return found


def hold_debrief(
    store: Store,
    actor: str,
    code: str,
    *,
    held_at: str | None = None,
    summary: str | None = None,
) -> dict[str, object]:
    when = timeutil.parse_datetime(held_at, "held_at") if held_at else timeutil.now_utc()
    if when > timeutil.now_utc():
        raise ValidationError("held_at must not be in the future", code="date_in_future")
    clean_summary = (
        validation.optional_text(summary, "summary", max_length=4000) if summary else None
    )
    with store.write_transaction():
        debrief = get_debrief(store.conn, code)
        records.require_transition(
            vocab_debrief.DEBRIEF_TRANSITIONS,
            str(debrief["status"]),
            "held",
            "debrief",
            str(debrief["code"]),
        )
        store.conn.execute(
            "UPDATE debriefs SET status = 'held', held_at = ?, "
            "summary = COALESCE(?, summary), updated_at = ? WHERE id = ?",
            (timeutil.format_datetime(when), clean_summary, timeutil.now_stamp(), debrief["id"]),
        )
        store.audit(
            actor,
            "hold",
            "debrief",
            records.record_id(debrief),
            {"code": debrief["code"], "held_at": timeutil.format_datetime(when)},
        )
    return get_debrief(store.conn, code)


def cancel_debrief(store: Store, actor: str, code: str, *, reason: str) -> dict[str, object]:
    clean_reason = validation.require_text(reason, "reason", max_length=500)
    with store.write_transaction():
        debrief = get_debrief(store.conn, code)
        records.require_transition(
            vocab_debrief.DEBRIEF_TRANSITIONS,
            str(debrief["status"]),
            "cancelled",
            "debrief",
            str(debrief["code"]),
        )
        store.conn.execute(
            "UPDATE debriefs SET status = 'cancelled', cancelled_at = ?, "
            "cancel_reason = ?, updated_at = ? WHERE id = ?",
            (timeutil.now_stamp(), clean_reason, timeutil.now_stamp(), debrief["id"]),
        )
        store.audit(
            actor,
            "cancel",
            "debrief",
            records.record_id(debrief),
            {"code": debrief["code"], "reason": clean_reason},
        )
    return get_debrief(store.conn, code)


def _close_blockers(
    conn: sqlite3.Connection, debrief: dict[str, object], summary: str, no_lessons: str
) -> list[str]:
    blockers: list[str] = []
    if not summary.strip():
        blockers.append("summary is blank")
    attended = conn.execute(
        "SELECT m.code AS member_code FROM debrief_attendees a "
        "JOIN members m ON m.id = a.member_id "
        "WHERE a.debrief_id = ? AND a.attended = 1",
        (debrief["id"],),
    ).fetchall()
    present = {str(row["member_code"]) for row in attended}
    if len(present) < vocab_debrief.DEBRIEF_QUORUM:
        blockers.append(
            f"quorum not met: {len(present)} attended, need at least {vocab_debrief.DEBRIEF_QUORUM}"
        )
    if debrief["facilitator_code"] not in present:
        blockers.append(f"facilitator {debrief['facilitator_code']} not marked attended")
    if int(str(debrief["lesson_count"])) == 0 and not no_lessons.strip():
        blockers.append("no lessons recorded and no no-lessons statement given")
    return blockers


def close_debrief(
    store: Store,
    actor: str,
    code: str,
    *,
    summary: str | None = None,
    no_lessons: str | None = None,
) -> dict[str, object]:
    clean_summary = (
        validation.optional_text(summary, "summary", max_length=4000) if summary else None
    )
    clean_no_lessons = (
        validation.optional_text(no_lessons, "no_lessons", max_length=1000) if no_lessons else None
    )
    with store.write_transaction():
        debrief = get_debrief(store.conn, code)
        records.require_transition(
            vocab_debrief.DEBRIEF_TRANSITIONS,
            str(debrief["status"]),
            "closed",
            "debrief",
            str(debrief["code"]),
        )
        final_summary = clean_summary if clean_summary is not None else str(debrief["summary"])
        final_no_lessons = (
            clean_no_lessons
            if clean_no_lessons is not None
            else str(debrief["no_lessons_statement"])
        )
        blockers = _close_blockers(store.conn, debrief, final_summary, final_no_lessons)
        if blockers:
            raise ConflictError(
                f"debrief {debrief['code']} cannot close: " + "; ".join(blockers),
                code="debrief_close_blocked",
            )
        store.conn.execute(
            "UPDATE debriefs SET status = 'closed', closed_at = ?, summary = ?, "
            "no_lessons_statement = ?, updated_at = ? WHERE id = ?",
            (
                timeutil.now_stamp(),
                final_summary,
                final_no_lessons,
                timeutil.now_stamp(),
                debrief["id"],
            ),
        )
        store.audit(
            actor,
            "close",
            "debrief",
            records.record_id(debrief),
            {
                "code": debrief["code"],
                "lessons": debrief["lesson_count"],
                "attended": debrief["attended_count"],
            },
        )
    return get_debrief(store.conn, code)


def _require_open_for_attendees(debrief: dict[str, object]) -> None:
    if debrief["status"] not in ("scheduled", "held"):
        raise ConflictError(
            f"debrief {debrief['code']} is {debrief['status']}; attendees can only "
            "be added or marked while scheduled or held",
            code="debrief_not_open_for_attendees",
        )


def _attendee_dict(row: sqlite3.Row) -> dict[str, object]:
    attendee = records.row_dict(row, _ATTENDEE_FIELDS)
    attendee["attended"] = bool(attendee["attended"])
    return attendee


def add_attendee(
    store: Store,
    actor: str,
    *,
    debrief_code: str,
    member_code: str,
    role: str,
    attended: bool = False,
) -> dict[str, object]:
    clean_role = validation.require_choice(role, "role", vocab_debrief.ATTENDEE_ROLES)
    with store.write_transaction():
        debrief = get_debrief(store.conn, debrief_code)
        _require_open_for_attendees(debrief)
        member = members.get_member(store.conn, member_code)
        clash = store.conn.execute(
            "SELECT id FROM debrief_attendees WHERE debrief_id = ? AND member_id = ?",
            (debrief["id"], member["id"]),
        ).fetchone()
        if clash is not None:
            raise DuplicateError(
                f"member {member['code']} is already an attendee of debrief {debrief['code']}",
                code="duplicate_attendee",
            )
        new_id = store.insert_audited(
            actor,
            "add_attendee",
            "debrief",
            "INSERT INTO debrief_attendees(debrief_id, member_id, role, attended, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                debrief["id"],
                member["id"],
                clean_role,
                1 if attended else 0,
                timeutil.now_stamp(),
                timeutil.now_stamp(),
            ),
            {"code": debrief["code"], "member": member["code"], "role": clean_role},
        )
    row = store.conn.execute(_ATTENDEE_SELECT + "WHERE a.id = ?", (new_id,)).fetchone()
    return _attendee_dict(row)


def list_attendees(conn: sqlite3.Connection, debrief_code: str) -> list[dict[str, object]]:
    debrief = get_debrief(conn, debrief_code)
    rows = conn.execute(
        _ATTENDEE_SELECT + "WHERE a.debrief_id = ? ORDER BY m.code", (debrief["id"],)
    ).fetchall()
    return [_attendee_dict(row) for row in rows]


def mark_attendance(
    store: Store, actor: str, *, debrief_code: str, member_code: str, attended: bool
) -> dict[str, object]:
    with store.write_transaction():
        debrief = get_debrief(store.conn, debrief_code)
        _require_open_for_attendees(debrief)
        member = members.get_member(store.conn, member_code)
        cursor = store.conn.execute(
            "UPDATE debrief_attendees SET attended = ?, updated_at = ? "
            "WHERE debrief_id = ? AND member_id = ?",
            (1 if attended else 0, timeutil.now_stamp(), debrief["id"], member["id"]),
        )
        if cursor.rowcount == 0:
            raise ConflictError(
                f"member {member['code']} is not an attendee of debrief {debrief['code']}",
                code="attendee_not_found",
            )
        store.audit(
            actor,
            "mark_attendance",
            "debrief",
            records.record_id(debrief),
            {"code": debrief["code"], "member": member["code"], "attended": attended},
        )
    row = store.conn.execute(
        _ATTENDEE_SELECT + "WHERE a.debrief_id = ? AND a.member_id = ?",
        (debrief["id"], member["id"]),
    ).fetchone()
    return _attendee_dict(row)
