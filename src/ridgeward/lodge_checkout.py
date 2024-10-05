"""Lodge check-out: late fee, dirty room, and turnover task.

Check-in stays in ``lodge_stays``; leaving is its mirror --
after 11:00 on the check-out date the late fee rings onto the
folio, the room dirties, and its turnover task rises, all in
one write transaction, settling the folio only at exactly
zero once the fee lands.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil
from ridgeward.errors import ConflictError
from ridgeward.lodge_fees import late_fee_cents
from ridgeward.lodge_folio_totals import refresh_folio
from ridgeward.lodge_housekeeping_status import raise_turnover
from ridgeward.lodge_reservations import get_reservation, reservation_view
from ridgeward.lodge_rooms import get_room
from ridgeward.lodge_stay_moves import move_room, ring_fee
from ridgeward.store import Store
from ridgeward.ticketing_common import num


def check_out(store: Store, actor: str, code: str, *, at: str | None = None) -> dict[str, object]:
    """End an in-house stay: late fee, dirty room, turnover task.

    The folio settles in the same transaction only if the
    balance is exactly zero once the late fee lands; a guest
    who still owes leaves an open folio, never a settled one.
    """
    left = dc.moment(at, "at")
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
        store.update_stamped(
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
            ),
            {
                "code": code,
                "from": "checked_in",
                "to": "checked_out",
                "room": res["room_code"],
                "late_fee_cents": fee,
            },
        )
        move_room(store, actor, room, "dirty", f"checked out reservation {code}", code)
        ring_fee(
            store,
            actor,
            res,
            fee,
            kind="late_checkout",
            description=f"Late check-out {timeutil.format_datetime(left)}",
        )
        task_code = raise_turnover(store, actor, room, res, timeutil.format_date(left.date()))
        refresh_folio(store, actor, get_reservation(store.conn, code))
    view = reservation_view(store.conn, code)
    view["turnover_task"] = task_code
    view["room_status"] = "dirty"
    return view
