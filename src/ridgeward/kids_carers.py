"""Kids club carers: member-linked duty in a room for a day.

A carer is a patrol member signed in to one room on one duty
date, as lead or assistant, holding the certifications the role
requires valid that day. Presence is what ratio cover counts:
signing out is refused while it would leave children present in
the room below ratio or without a lead, so cover cannot quietly
walk away mid-session.
"""

from __future__ import annotations

import sqlite3

from ridgeward import members, records, timeutil, validation
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.kids_common import (
    carer_counts,
    clean_day,
    clean_notes,
    missing_carer_certs,
    moment,
    present_children,
    required_carers,
    window_rows,
)
from ridgeward.kids_rooms import get_room
from ridgeward.store import Store
from ridgeward.vocab_kids import CARER_CERTIFICATIONS, CARER_ROLES, CARER_STATUSES

_CARER_SELECT = (
    "SELECT c.*, r.code AS room_code, r.age_band AS age_band, "
    "m.code AS member_code, m.name AS member_name "
    "FROM kids_carers c "
    "JOIN kids_rooms r ON r.id = c.room_id "
    "JOIN members m ON m.id = c.member_id "
)
_CARER_FIELDS_TEXT = (
    "id room_code age_band member_code member_name duty_date role status "
    "signed_in_at signed_out_at notes"
)
_CARER_FIELDS: tuple[str, ...] = tuple(_CARER_FIELDS_TEXT.split())


def _carer_dict(row: sqlite3.Row) -> dict[str, object]:
    record = records.row_dict(row, _CARER_FIELDS)
    record["required_certifications"] = list(CARER_CERTIFICATIONS[str(record["role"])])
    return record


def _get_carer(conn: sqlite3.Connection, carer_pk: int) -> dict[str, object]:
    row = conn.execute(_CARER_SELECT + "WHERE c.id = ?", (carer_pk,)).fetchone()
    return _carer_dict(row)


def assign_carer(
    store: Store,
    actor: str,
    *,
    room_code: str,
    member_code: str,
    role: str = "assistant",
    duty_date: str | None = None,
    at: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    """Sign a qualified member in to a room for a duty day.

    The member must be active and hold the role's certifications
    valid on the duty date, and cannot be present in two rooms
    at once. Signing in again after signing out is a fresh row,
    so the day's comings and goings stay on the record.
    """
    clean_role = validation.require_choice(role, "role", CARER_ROLES)
    signed_in = moment(at, "at")
    duty = clean_day(duty_date, "duty_date") if duty_date else signed_in.date()
    if signed_in.date() != duty:
        raise ValidationError("sign-in time must fall on the duty date", code="duty_date_mismatch")
    with store.write_transaction():
        room = get_room(store.conn, room_code)
        if room["status"] == "maintenance":
            raise ConflictError(
                f"room {room['code']} is in maintenance; no carers sign in",
                code="room_in_maintenance",
            )
        member = members.active_member(
            store.conn, member_code, "carer", error_code="carer_not_active"
        )
        missing = missing_carer_certs(store.conn, int(str(member["id"])), clean_role, duty)
        if missing:
            raise ConflictError(
                f"carer {member['code']} lacks {', '.join(missing)} for a {clean_role} "
                f"duty on {timeutil.format_date(duty)}",
                code="carer_not_qualified",
            )
        elsewhere = store.conn.execute(
            "SELECT r.code AS room_code FROM kids_carers c "
            "JOIN kids_rooms r ON r.id = c.room_id "
            "WHERE c.member_id = ? AND c.duty_date = ? AND c.status = 'present'",
            (member["id"], timeutil.format_date(duty)),
        ).fetchone()
        if elsewhere is not None:
            raise ConflictError(
                f"carer {member['code']} is already present in room "
                f"{elsewhere['room_code']} on {timeutil.format_date(duty)}",
                code="carer_double_booked",
            )
        stamp = timeutil.now_stamp()
        new_id = store.insert_audited(
            actor,
            "create",
            "kids_carer",
            "INSERT INTO kids_carers(room_id, member_id, duty_date, role, status, "
            "signed_in_at, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'present', ?, ?, ?, ?)",
            (
                room["id"],
                member["id"],
                timeutil.format_date(duty),
                clean_role,
                timeutil.format_datetime(signed_in),
                clean_notes(notes),
                stamp,
                stamp,
            ),
            {"room": room["code"], "member": member["code"], "role": clean_role},
        )
    return _get_carer(store.conn, new_id)


def list_carers(
    conn: sqlite3.Connection,
    *,
    room_code: str | None = None,
    member_code: str | None = None,
    role: str | None = None,
    status: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    room_filter = int(str(get_room(conn, room_code)["id"])) if room_code else None
    member_filter = members.member_id(conn, member_code) if member_code else None
    rows = window_rows(
        conn,
        _CARER_SELECT,
        equals=(
            ("c.room_id", room_filter),
            ("c.member_id", member_filter),
            ("c.role", validation.optional_choice(role, "role", CARER_ROLES)),
            ("c.status", validation.optional_choice(status, "status", CARER_STATUSES)),
        ),
        date_column="c.duty_date",
        from_on=from_on,
        to_on=to_on,
        order_by="c.duty_date, r.code, m.code",
    )
    return [_carer_dict(row) for row in rows]


def sign_out_carer(
    store: Store,
    actor: str,
    *,
    room_code: str,
    member_code: str,
    duty_date: str | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Sign a carer out, unless the room still needs their cover.

    With children present, the carers remaining must still
    ratio-cover them with a lead among them; the last lead
    cannot leave a room of children to assistants alone.
    """
    signed_out = moment(at, "at")
    duty = clean_day(duty_date, "duty_date") if duty_date else signed_out.date()
    with store.write_transaction():
        room = get_room(store.conn, room_code)
        member = members.get_member(store.conn, member_code)
        row = store.conn.execute(
            "SELECT * FROM kids_carers WHERE room_id = ? AND member_id = ? "
            "AND duty_date = ? AND status = 'present' ORDER BY id DESC",
            (room["id"], member["id"], timeutil.format_date(duty)),
        ).fetchone()
        if row is None:
            raise ConflictError(
                f"carer {member['code']} is not present in room {room['code']} "
                f"on {timeutil.format_date(duty)}",
                code="carer_not_present",
            )
        if signed_out < timeutil.parse_stored_datetime(str(row["signed_in_at"])):
            raise ValidationError(
                "sign-out time is before the sign-in time", code="sign_out_before_sign_in"
            )
        children = present_children(store.conn, int(str(room["id"])))
        if children > 0:
            present, leads = carer_counts(
                store.conn, int(str(room["id"])), timeutil.format_date(duty)
            )
            remaining = present - 1
            leads_left = leads - (1 if row["role"] == "lead" else 0)
            needed = required_carers(children, str(room["age_band"]))
            if remaining < needed or leads_left < 1:
                raise ConflictError(
                    f"carer {member['code']} cannot sign out: {children} children "
                    f"present in room {room['code']} need {needed} carers including "
                    f"a lead, leaving would leave {remaining} and {leads_left} leads",
                    code="ratio_not_met",
                )
        store.conn.execute(
            "UPDATE kids_carers SET status = 'signed_out', signed_out_at = ?, "
            "updated_at = ? WHERE id = ?",
            (timeutil.format_datetime(signed_out), timeutil.now_stamp(), row["id"]),
        )
        store.audit(
            actor,
            "status",
            "kids_carer",
            int(row["id"]),
            {
                "room": room["code"],
                "member": member["code"],
                "from": "present",
                "to": "signed_out",
            },
        )
        carer_pk = int(row["id"])
    return _get_carer(store.conn, carer_pk)
