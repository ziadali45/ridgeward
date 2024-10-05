"""Check-in: room assignment and the early fee.

Check-in assigns one inspected-ready room of the reserved
type at the reserved property, refusing any room another
in-house stay already holds over the same nights. Arriving
before 15:00 on the check-in date rings an exact early fee
onto the folio, all in one write transaction. Check-out, its
mirror, lives in ``lodge_checkout``.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil
from ridgeward.errors import ConflictError
from ridgeward.lodge_catalog import require_open_property
from ridgeward.lodge_fees import early_fee_cents
from ridgeward.lodge_folio_totals import refresh_folio
from ridgeward.lodge_reservations import get_reservation, reservation_view
from ridgeward.lodge_rooms import get_room
from ridgeward.lodge_stay_moves import move_room, ring_fee
from ridgeward.store import Store
from ridgeward.ticketing_common import num


def check_in(
    store: Store, actor: str, code: str, *, room_code: str, at: str | None = None
) -> dict[str, object]:
    """Assign a ready room to a confirmed reservation, in house."""
    arrived = dc.moment(at, "at")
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
        store.update_stamped(
            actor,
            "status",
            "lodge_reservation",
            records.record_id(res),
            "UPDATE lodge_reservations SET status = 'checked_in', room_id = ?, "
            "checked_in_at = ?, early_fee_cents = ?, updated_at = ? WHERE id = ?",
            (room["id"], timeutil.format_datetime(arrived), fee),
            {
                "code": code,
                "from": "confirmed",
                "to": "checked_in",
                "room": room_code,
                "early_fee_cents": fee,
            },
        )
        move_room(store, actor, room, "occupied", f"checked in reservation {code}", code)
        ring_fee(
            store,
            actor,
            res,
            fee,
            kind="early_checkin",
            description=f"Early check-in {timeutil.format_datetime(arrived)}",
        )
        refresh_folio(store, actor, get_reservation(store.conn, code))
    return reservation_view(store.conn, code)
