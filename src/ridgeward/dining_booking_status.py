"""Dining reservation status: seat, complete, cancel, no-show.

Split from ``dining_bookings``, which keeps creating and
listing reservations against the venue seat count. Moving a
reservation through its life is a separate concern from
booking it: the transition table decides which moves exist,
cancelling always states why, and the stamped update leaves
the audit trail the desk argues from later.
"""

from __future__ import annotations

from ridgeward import dining_status, records
from ridgeward.dining_bookings import get_reservation
from ridgeward.store import Store
from ridgeward.vocab_dining import RESERVATION_STATUSES, RESERVATION_TRANSITIONS


def set_reservation_status(
    store: Store,
    actor: str,
    code: str,
    status: str,
    *,
    reason: str | None = None,
) -> dict[str, object]:
    """Seat, complete, cancel, or no-show a reservation.

    Cancelling always states why -- the reason is the record the
    desk argues from later -- while a no-show reason is optional
    colour on a guest who simply never arrived.
    """
    clean_status, clean_reason = dining_status.required_status_reason(
        status,
        RESERVATION_STATUSES,
        reason,
        required_for=("cancelled",),
        action="cancel a reservation",
    )
    with store.write_transaction():
        reservation = get_reservation(store.conn, code)
        records.require_transition(
            RESERVATION_TRANSITIONS, reservation, clean_status, "dining reservation"
        )
        store.update_stamped(
            actor,
            "status",
            "dining_reservation",
            records.record_id(reservation),
            "UPDATE dining_reservations SET status = ?, status_reason = ?, "
            "updated_at = ? WHERE id = ?",
            (clean_status, clean_reason),
            {
                "code": reservation["code"],
                "from": reservation["status"],
                "to": clean_status,
                "reason": clean_reason,
            },
        )
    return get_reservation(store.conn, code)
