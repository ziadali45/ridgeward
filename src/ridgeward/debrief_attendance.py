"""Debrief attendance.

debriefs schedules and closes the debrief; this module
seats attendees and marks who actually came."""

from __future__ import annotations

from ridgeward import members, records, timeutil, validation, vocab_debrief
from ridgeward.debriefs import get_debrief
from ridgeward.errors import ConflictError, DuplicateError
from ridgeward.store import Store

_ATTENDEE_SELECT = (
    "SELECT a.id, d.code AS debrief_code, m.code AS member_code, "
    "m.name AS member_name, a.role, a.attended "
    "FROM debrief_attendees a JOIN debriefs d ON d.id = a.debrief_id "
    "JOIN members m ON m.id = a.member_id "
)


_ATTENDEE_FIELDS = ("id", "debrief_code", "member_code", "member_name", "role", "attended")


def _require_open_for_attendees(debrief: dict[str, object]) -> None:
    if debrief["status"] not in ("scheduled", "held"):
        raise ConflictError(
            f"debrief {debrief['code']} is {debrief['status']}; attendees can only "
            "be added or marked while scheduled or held",
            code="debrief_not_open_for_attendees",
        )


def _attendee_dict(row: records.Row) -> dict[str, object]:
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


def list_attendees(conn: records.Connection, debrief_code: str) -> list[dict[str, object]]:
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
