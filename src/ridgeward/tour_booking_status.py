"""Tour booking status moves.

tour_bookings creates the booking; this module moves it:
cancel with settlement, waiver signing, check-in, and
no-show."""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.tour_bookings import get_booking
from ridgeward.tour_common import cancellation_terms


def _require_booked(booking: dict[str, object], action: str) -> None:
    if booking["status"] != "booked":
        raise ConflictError(
            f"booking {booking['code']} is {booking['status']} and cannot {action}",
            code="booking_not_booked",
        )


def _audit_booking(
    store: Store, actor: str, booking: dict[str, object], detail: dict[str, object]
) -> None:
    """Audit one booking status move with its settling figures."""
    store.audit(actor, "status", "tour_booking", records.record_id(booking), detail)


def _settle(
    store: Store,
    actor: str,
    booking: dict[str, object],
    *,
    status: str,
    fee_cents: int,
    refund_cents: int,
    reason: str,
    at_text: str,
) -> None:
    """Settle a booking cancelled or no-show, audited with its money."""
    store.conn.execute(
        "UPDATE tour_bookings SET status = ?, cancellation_fee_cents = ?, "
        "refund_cents = ?, cancel_reason = ?, settled_at = ?, updated_at = ? "
        "WHERE id = ?",
        (status, fee_cents, refund_cents, reason, at_text, timeutil.now_stamp(), booking["id"]),
    )
    _audit_booking(
        store,
        actor,
        booking,
        {
            "code": booking["code"],
            "from": booking["status"],
            "to": status,
            "reason": reason,
            "cancellation_fee_cents": fee_cents,
            "refund_cents": refund_cents,
        },
    )


def cancel_booking(
    store: Store, actor: str, code: str, *, reason: str | None = None, at: str | None = None
) -> dict[str, object]:
    """Cancel a booked party on the exact tier for its notice."""
    clean_reason = dc.require_reason(reason, "cancel a booking")
    cancelled_at = dc.moment(at, "at")
    with store.write_transaction():
        booking = get_booking(store.conn, code)
        _require_booked(booking, "cancel")
        starts = timeutil.parse_stored_datetime(str(booking["departure_starts_at"]))
        if cancelled_at >= starts:
            raise ConflictError(
                f"booking {booking['code']} cannot cancel at or after the "
                f"{booking['departure_starts_at']} departure start",
                code="cancellation_after_start",
            )
        terms = cancellation_terms(dc.num(booking, "total_cents"), starts, cancelled_at)
        _settle(
            store,
            actor,
            booking,
            status="cancelled",
            fee_cents=terms["cancellation_fee_cents"],
            refund_cents=terms["refund_cents"],
            reason=clean_reason,
            at_text=timeutil.format_datetime(cancelled_at),
        )
    settled = get_booking(store.conn, code)
    settled.update(terms)
    return settled


def sign_waiver(store: Store, actor: str, code: str, *, at: str | None = None) -> dict[str, object]:
    """Record the party's signed waiver before check-in."""
    signed_at = dc.moment(at, "at")
    with store.write_transaction():
        booking = get_booking(store.conn, code)
        _require_booked(booking, "sign a waiver")
        if booking["waiver_signed"]:
            raise ValidationError(
                f"booking {booking['code']} already has a signed waiver", code="no_changes"
            )
        store.execute_audited(
            actor,
            "update",
            "tour_booking",
            records.record_id(booking),
            "UPDATE tour_bookings SET waiver_signed = 1, waiver_signed_at = ?, "
            "updated_at = ? WHERE id = ?",
            (timeutil.format_datetime(signed_at), timeutil.now_stamp(), booking["id"]),
            {"code": booking["code"], "fields": ["waiver_signed"]},
        )
    return get_booking(store.conn, code)


def check_in_booking(
    store: Store, actor: str, code: str, *, at: str | None = None
) -> dict[str, object]:
    """Check a party in: signed waiver, confirmed departure."""
    checked_at = dc.moment(at, "at")
    with store.write_transaction():
        booking = get_booking(store.conn, code)
        _require_booked(booking, "check in")
        if not booking["waiver_signed"]:
            raise ConflictError(
                f"booking {booking['code']} has no signed waiver and cannot check in",
                code="waiver_required",
            )
        records.require_status(
            booking,
            "confirmed",
            "departure",
            "departure_not_confirmed",
            item=booking["departure_code"],
            field="departure_status",
        )
        store.conn.execute(
            "UPDATE tour_bookings SET status = 'checked_in', checked_in_at = ?, "
            "updated_at = ? WHERE id = ?",
            (timeutil.format_datetime(checked_at), timeutil.now_stamp(), booking["id"]),
        )
        _audit_booking(
            store,
            actor,
            booking,
            {"code": booking["code"], "from": "booked", "to": "checked_in"},
        )
    return get_booking(store.conn, code)


def no_show_booking(
    store: Store, actor: str, code: str, *, reason: str | None = None, at: str | None = None
) -> dict[str, object]:
    """Mark a party no-show; the whole total stays as the fee."""
    clean_reason = validation.optional_text(reason, "reason", max_length=300)
    settled_at = dc.moment(at, "at")
    with store.write_transaction():
        booking = get_booking(store.conn, code)
        _require_booked(booking, "no-show")
        if booking["departure_status"] not in ("confirmed", "departed"):
            raise ConflictError(
                f"departure {booking['departure_code']} is "
                f"{booking['departure_status']}; no-shows settle once confirmed",
                code="departure_not_confirmed",
            )
        _settle(
            store,
            actor,
            booking,
            status="no_show",
            fee_cents=dc.num(booking, "total_cents"),
            refund_cents=0,
            reason=clean_reason,
            at_text=timeutil.format_datetime(settled_at),
        )
    return get_booking(store.conn, code)
