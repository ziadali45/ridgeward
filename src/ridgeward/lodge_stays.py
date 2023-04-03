"""Check-in and check-out: room assignment, early and late fees.

Check-in assigns one inspected-ready room of the reserved
type at the reserved property, refusing any room another
in-house stay already holds over the same nights. Arriving
before 15:00 on the check-in date rings an exact early fee
onto the folio; leaving after 11:00 on the check-out date
rings the late fee, dirties the room, and raises its
turnover task, all in one write transaction each.
"""

from __future__ import annotations

from ridgeward import records, timeutil
from ridgeward.dining_common import (
    moment,
)
from ridgeward.errors import ConflictError
from ridgeward.lodge_catalog import require_open_property
from ridgeward.lodge_common import (
    early_fee_cents,
    late_fee_cents,
    refresh_folio,
)
from ridgeward.lodge_folio import insert_charge
from ridgeward.lodge_housekeeping import raise_turnover
from ridgeward.lodge_reservations import get_reservation, reservation_view
from ridgeward.lodge_rooms import get_room
from ridgeward.store import Store
from ridgeward.ticketing_common import num


def check_in(
    store: Store, actor: str, code: str, *, room_code: str, at: str | None = None
) -> dict[str, object]:
    """Assign a ready room to a confirmed reservation, in house."""
    arrived = moment(at, "at")
    with store.write_transaction():
        res = get_reservation(store.conn, code)
        records.require_status(res, "confirmed", "lodge reservation", "reservation_not_confirmed")
        require_open_property(store.conn, str(res["property_code"]))
        check_in_on = timeutil.parse_stored_date(str(res["check_in_on"]))
        check_out_on = timeutil.parse_stored_date(str(res["check_out_on"]))
        if arrived.date() < check_in_on:
            raise ConflictError(
                f"reservation {code} checks in {res['check_in_on']}; "
                f"{timeutil.format_date(arrived.date())} is before the stay",
                code="checkin_before_stay",
            )
        if arrived.date() >= check_out_on:
            raise ConflictError(
                f"reservation {code} checked out {res['check_out_on']}; the stay is already over",
                code="checkin_after_stay",
            )
        room = get_room(store.conn, room_code)
        if room["property_code"] != res["property_code"] or (
            room["room_type_code"] != res["room_type_code"]
        ):
            raise ConflictError(
                f"room {room_code} is a {room['room_type_code']} at "
                f"{room['property_code']}, reservation {code} booked a "
                f"{res['room_type_code']} at {res['property_code']}",
                code="room_assignment_mismatch",
            )
        clash = store.conn.execute(
            "SELECT code, check_in_on, check_out_on FROM lodge_reservations "
            "WHERE room_id = ? AND status = 'checked_in' AND id != ? "
            "AND check_in_on < ? AND check_out_on > ? ORDER BY check_in_on",
            (room["id"], res["id"], res["check_out_on"], res["check_in_on"]),
        ).fetchone()
        if clash is not None:
            raise ConflictError(
                f"room {room_code} is held by reservation {clash['code']} "
                f"{clash['check_in_on']} to {clash['check_out_on']}",
                code="room_overlap",
            )
        records.require_status(room, "ready", "lodge room", "room_not_ready")
        fee = early_fee_cents(num(res, "first_night_cents"), arrived, check_in_on)
        store.execute_audited(
            actor,
            "status",
            "lodge_reservation",
            records.record_id(res),
            "UPDATE lodge_reservations SET status = 'checked_in', room_id = ?, "
            "checked_in_at = ?, early_fee_cents = ?, updated_at = ? WHERE id = ?",
            (room["id"], timeutil.format_datetime(arrived), fee, timeutil.now_stamp(), res["id"]),
            {
                "code": code,
                "from": "confirmed",
                "to": "checked_in",
                "room": room_code,
                "early_fee_cents": fee,
            },
        )
        store.execute_audited(
            actor,
            "status",
            "lodge_room",
            records.record_id(room),
            "UPDATE lodge_rooms SET status = 'occupied', status_reason = ?, "
            "updated_at = ? WHERE id = ?",
            (f"checked in reservation {code}", timeutil.now_stamp(), room["id"]),
            {"code": room_code, "from": "ready", "to": "occupied", "reservation": code},
        )
        if fee:
            insert_charge(
                store,
                actor,
                res,
                kind="early_checkin",
                description=f"Early check-in {timeutil.format_datetime(arrived)}",
                quantity=1,
                unit_cents=fee,
            )
        refresh_folio(store, actor, get_reservation(store.conn, code))
    return reservation_view(store.conn, code)


def check_out(store: Store, actor: str, code: str, *, at: str | None = None) -> dict[str, object]:
    """End an in-house stay: late fee, dirty room, turnover task.

    The folio settles in the same transaction only if the
    balance is exactly zero once the late fee lands; a guest
    who still owes leaves an open folio, never a settled one.
    """
    left = moment(at, "at")
    with store.write_transaction():
        res = get_reservation(store.conn, code)
        records.require_status(res, "checked_in", "lodge reservation", "reservation_not_in_house")
        arrived = timeutil.parse_stored_datetime(str(res["checked_in_at"]))
        if left < arrived:
            raise ConflictError(
                f"reservation {code} checked in {res['checked_in_at']}; "
                "check-out cannot precede it",
                code="checkout_before_checkin",
            )
        fee = late_fee_cents(
            num(res, "last_night_cents"),
            left,
            timeutil.parse_stored_date(str(res["check_out_on"])),
        )
        room = get_room(store.conn, str(res["room_code"]))
        store.execute_audited(
            actor,
            "status",
            "lodge_reservation",
            records.record_id(res),
            "UPDATE lodge_reservations SET status = 'checked_out', "
            "checked_out_at = ?, settled_at = ?, late_fee_cents = ?, "
            "updated_at = ? WHERE id = ?",
            (
                timeutil.format_datetime(left),
                timeutil.format_datetime(left),
                fee,
                timeutil.now_stamp(),
                res["id"],
            ),
            {
                "code": code,
                "from": "checked_in",
                "to": "checked_out",
                "room": res["room_code"],
                "late_fee_cents": fee,
            },
        )
        store.execute_audited(
            actor,
            "status",
            "lodge_room",
            records.record_id(room),
            "UPDATE lodge_rooms SET status = 'dirty', status_reason = ?, "
            "updated_at = ? WHERE id = ?",
            (f"checked out reservation {code}", timeutil.now_stamp(), room["id"]),
            {"code": res["room_code"], "from": room["status"], "to": "dirty", "reservation": code},
        )
        if fee:
            insert_charge(
                store,
                actor,
                res,
                kind="late_checkout",
                description=f"Late check-out {timeutil.format_datetime(left)}",
                quantity=1,
                unit_cents=fee,
            )
        task_code = raise_turnover(store, actor, room, res, timeutil.format_date(left.date()))
        refresh_folio(store, actor, get_reservation(store.conn, code))
    view = reservation_view(store.conn, code)
    view["turnover_task"] = task_code
    view["room_status"] = "dirty"
    return view
