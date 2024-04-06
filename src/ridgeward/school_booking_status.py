"""Lesson booking status moves and cancellation settlement.

Split from ``school_bookings``: confirm, complete, or no-show a
booking, and cancel a live one keeping the snapshotted fee
inside the free window or refunding in full outside it.
Creation and listing stay in ``school_bookings``.
"""

from __future__ import annotations

from ridgeward import records, school_common, timeutil, validation, vocab_school
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.school_bookings import get_booking
from ridgeward.store import Store


def advance_booking(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    """Confirm, complete, or no-show a booking (cancelling is separate)."""
    clean_status = validation.require_choice(status, "status", vocab_school.BOOKING_STATUSES)
    if clean_status == "cancelled":
        raise ValidationError(
            "use booking-cancel to cancel, so the fee and refund are computed",
            code="use_booking_cancel",
        )
    with store.write_transaction():
        booking = get_booking(store.conn, code)
        records.require_transition(
            vocab_school.BOOKING_TRANSITIONS, booking, clean_status, "lesson booking"
        )
        records.apply_status(
            store, actor, "lesson_bookings", "lesson_booking", booking, clean_status
        )
    return get_booking(store.conn, code)


def cancel_booking(
    store: Store, actor: str, code: str, *, at: str | None = None
) -> dict[str, object]:
    """Cancel a live booking, keeping the fee or refunding in full."""
    cancelled = school_common.moment(at, "at")
    with store.write_transaction():
        booking = get_booking(store.conn, code)
        if booking["status"] not in vocab_school.BOOKING_LIVE_STATUSES:
            raise ConflictError(
                f"lesson booking {booking['code']} is {booking['status']} and cannot be cancelled",
                code="booking_not_cancellable",
            )
        starts = timeutil.parse_stored_datetime(str(booking["starts_at"]))
        fee, refund, free = school_common.cancel_outcome(
            int(str(booking["total_cents"])),
            int(str(booking["cancel_fee_pct"])),
            starts,
            cancelled,
        )
        store.execute_audited(
            actor,
            "cancel",
            "lesson_booking",
            records.record_id(booking),
            "UPDATE lesson_bookings SET status = 'cancelled', cancelled_at = ?, "
            "cancel_fee_cents = ?, refund_cents = ?, updated_at = ? WHERE id = ?",
            (
                timeutil.format_datetime(cancelled),
                fee,
                refund,
                timeutil.now_stamp(),
                booking["id"],
            ),
            {
                "code": booking["code"],
                "free": free,
                "fee_cents": fee,
                "refund_cents": refund,
            },
        )
    result = get_booking(store.conn, code)
    result["free_cancellation"] = free
    return result
