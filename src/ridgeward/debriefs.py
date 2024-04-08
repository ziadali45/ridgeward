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

from ridgeward import incidents, members, records, timeutil, validation, vocab_debrief
from ridgeward.errors import ConflictError, DuplicateError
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
_DEBRIEF_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code incident_code incident_severity incident_status facilitator_code "
    "scheduled_at status summary no_lessons_statement held_at closed_at "
    "cancelled_at cancel_reason attendee_count attended_count lesson_count "
    "action_count open_action_count"
)


def get_debrief(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _DEBRIEF_SELECT + "WHERE d.code = ?", code, "debrief", "debrief_not_found"
    )
    return records.row_dict(row, _DEBRIEF_FIELDS)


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
        facilitator = members.active_member(store.conn, facilitator_code, "facilitator")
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
    conn: records.Connection,
    *,
    status: str | None = None,
    incident_code: str | None = None,
    facilitator_code: str | None = None,
    overdue_only: bool = False,
    as_of: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab_debrief.DEBRIEF_STATUSES)
    incident_pk = incidents.incident_id(conn, incident_code)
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
