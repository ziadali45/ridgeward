"""Kids club attendance: check-in and authorised check-out.

Check-in is gated three ways: the enrolment is live for that
session date, the room is open, and carers present that day
ratio-cover the children present including this one. Check-out
is earned the other way: only the guardian or an active
authorised pickup may collect, and the exact minutes present
and late fee per started 15 minutes settle on the row.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.kids_common import (
    clean_notes,
    clean_person,
    late_terms,
    moment,
    present_children,
    require_ratio,
    window_rows,
)
from ridgeward.kids_enrolments import authorised_pickup, get_enrolment
from ridgeward.kids_rooms import get_room, require_open_room
from ridgeward.store import Store
from ridgeward.vocab_kids import ATTENDANCE_STATUSES

_ATTENDANCE_SELECT = (
    "SELECT a.*, e.code AS enrolment_code, e.child_name AS child_name, "
    "e.guardian_name AS guardian_name, e.allergies AS allergies, "
    "e.medical_notes AS medical_notes, e.session_date AS session_date, "
    "r.code AS room_code, r.age_band AS age_band "
    "FROM kids_attendance a "
    "JOIN kids_enrolments e ON e.id = a.enrolment_id "
    "JOIN kids_rooms r ON r.id = a.room_id "
)
_ATTENDANCE_FIELDS_TEXT = (
    "id enrolment_code child_name guardian_name allergies medical_notes "
    "session_date room_code age_band status checked_in_at checked_out_at "
    "pickup_name minutes_present late_minutes late_blocks late_fee_cents notes"
)
_ATTENDANCE_FIELDS: tuple[str, ...] = tuple(_ATTENDANCE_FIELDS_TEXT.split())


def _get_attendance(conn: sqlite3.Connection, attendance_pk: int) -> dict[str, object]:
    row = conn.execute(_ATTENDANCE_SELECT + "WHERE a.id = ?", (attendance_pk,)).fetchone()
    return records.row_dict(row, _ATTENDANCE_FIELDS)


def _attendance_for(conn: sqlite3.Connection, enrolment_pk: int) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM kids_attendance WHERE enrolment_id = ?", (enrolment_pk,)
    ).fetchone()
    return row


def check_in(
    store: Store,
    actor: str,
    enrolment_code: str,
    *,
    at: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    """Check a child in, ratio cover permitting.

    The room must be open and the carers present that day must
    cover the children present plus this one under the band
    ratio, lead included; a room opened for fewer enrolled
    children refuses the child who would break the ratio.
    """
    checked_in = moment(at, "at")
    with store.write_transaction():
        enrolment = get_enrolment(store.conn, enrolment_code)
        if enrolment["status"] != "enrolled":
            raise ConflictError(
                f"enrolment {enrolment['code']} is {enrolment['status']} and cannot check in",
                code="enrolment_not_live",
            )
        if _attendance_for(store.conn, int(str(enrolment["id"]))) is not None:
            raise ConflictError(
                f"enrolment {enrolment['code']} has already checked in",
                code="already_checked_in",
            )
        if timeutil.format_date(checked_in.date()) != enrolment["session_date"]:
            raise ConflictError(
                f"enrolment {enrolment['code']} is for session "
                f"{enrolment['session_date']}, not {timeutil.format_date(checked_in.date())}",
                code="session_date_mismatch",
            )
        room = require_open_room(store.conn, str(enrolment["room_code"]))
        children = present_children(store.conn, int(str(room["id"]))) + 1
        require_ratio(
            store.conn,
            room=room,
            day_text=str(enrolment["session_date"]),
            children=children,
            action="check in another child",
        )
        stamp = timeutil.now_stamp()
        new_id = store.insert_audited(
            actor,
            "create",
            "kids_attendance",
            "INSERT INTO kids_attendance(enrolment_id, room_id, status, "
            "checked_in_at, notes, created_at, updated_at) "
            "VALUES (?, ?, 'present', ?, ?, ?, ?)",
            (
                enrolment["id"],
                room["id"],
                timeutil.format_datetime(checked_in),
                clean_notes(notes),
                stamp,
                stamp,
            ),
            {"enrolment": enrolment["code"], "room": room["code"]},
        )
    return _get_attendance(store.conn, new_id)


def check_out(
    store: Store,
    actor: str,
    enrolment_code: str,
    *,
    pickup_name: str,
    at: str | None = None,
) -> dict[str, object]:
    """Release a child only to an authorised pickup, fee exact.

    The collector must be the guardian or hold an active pickup
    entry; a removed or unknown name is refused and the child
    stays present. Minutes present run check-in to check-out,
    and every started 15 minutes past the snapshotted session
    end settles at the snapshotted late rate.
    """
    collector = clean_person(pickup_name, "pickup_name")
    checked_out = moment(at, "at")
    with store.write_transaction():
        enrolment = get_enrolment(store.conn, enrolment_code)
        row = _attendance_for(store.conn, int(str(enrolment["id"])))
        if row is None:
            raise ConflictError(
                f"enrolment {enrolment['code']} has not checked in",
                code="not_checked_in",
            )
        if row["status"] != "present":
            raise ConflictError(
                f"enrolment {enrolment['code']} has already checked out",
                code="already_checked_out",
            )
        authorised = authorised_pickup(store.conn, enrolment, collector)
        if authorised is None:
            raise ConflictError(
                f"{collector} is not authorised to collect {enrolment['child_name']} "
                f"on enrolment {enrolment['code']}",
                code="pickup_not_authorised",
            )
        checked_in = timeutil.parse_stored_datetime(str(row["checked_in_at"]))
        if checked_out < checked_in:
            raise ValidationError(
                "check-out time is before the check-in time", code="check_out_before_check_in"
            )
        if timeutil.format_date(checked_out.date()) != enrolment["session_date"]:
            raise ConflictError(
                f"check-out must fall on session {enrolment['session_date']}",
                code="session_date_mismatch",
            )
        minutes = int((checked_out - checked_in).total_seconds()) // 60
        terms = late_terms(
            int(str(enrolment["end_minute"])),
            int(str(enrolment["late_fee_cents"])),
            checked_out,
        )
        store.conn.execute(
            "UPDATE kids_attendance SET status = 'checked_out', checked_out_at = ?, "
            "pickup_name = ?, minutes_present = ?, late_minutes = ?, "
            "late_blocks = ?, late_fee_cents = ?, updated_at = ? WHERE id = ?",
            (
                timeutil.format_datetime(checked_out),
                authorised,
                minutes,
                terms["late_minutes"],
                terms["late_blocks"],
                terms["late_fee_cents"],
                timeutil.now_stamp(),
                row["id"],
            ),
        )
        store.audit(
            actor,
            "status",
            "kids_attendance",
            int(row["id"]),
            {
                "enrolment": enrolment["code"],
                "from": "present",
                "to": "checked_out",
                "pickup_name": authorised,
                "minutes_present": minutes,
                **terms,
            },
        )
        attendance_pk = int(row["id"])
    return _get_attendance(store.conn, attendance_pk)


def list_attendance(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    room_code: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    """Attendance rows in a session window, present or collected."""
    room_filter = int(str(get_room(conn, room_code)["id"])) if room_code else None
    rows = window_rows(
        conn,
        _ATTENDANCE_SELECT,
        equals=(
            ("a.room_id", room_filter),
            ("a.status", validation.optional_choice(status, "status", ATTENDANCE_STATUSES)),
        ),
        date_column="e.session_date",
        from_on=from_on,
        to_on=to_on,
        order_by="e.session_date, a.checked_in_at, e.code",
        search=search,
        search_columns=("e.code", "e.child_name", "a.pickup_name"),
    )
    return [records.row_dict(row, _ATTENDANCE_FIELDS) for row in rows]
