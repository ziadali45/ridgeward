"""Banquet menu tastings held before the event day.

A tasting records the client sampling the chosen menu: exact
attendees, exact fee, and an outcome the kitchen answers to.
It never attaches to a completed or cancelled booking, and a
tasting on or after the event date refuses outright.
"""

from __future__ import annotations

from ridgeward import banquet_booking_changes, banquet_bookings, records, timeutil, validation
from ridgeward import dining_common as dc
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.vocab_banquet import (
    MAX_TASTING_ATTENDEES,
    MAX_TASTING_FEE_CENTS,
    TASTING_OUTCOMES,
)

_TASTING_FIELDS: tuple[str, ...] = records.field_tuple(
    "id booking_code scheduled_on attendees fee_cents outcome notes"
)


def list_tastings(conn: records.Connection, *, booking_code: str) -> list[dict[str, object]]:
    """Every tasting recorded for one booking, oldest first."""
    booking = banquet_bookings.get_booking(conn, booking_code)
    rows = conn.execute(
        "SELECT t.*, b.code AS booking_code FROM banquet_tastings t "
        "JOIN banquet_bookings b ON b.id = t.booking_id "
        "WHERE t.booking_id = ? ORDER BY t.scheduled_on, t.id",
        (records.record_id(booking),),
    ).fetchall()
    return [records.row_dict(row, _TASTING_FIELDS) for row in rows]


def add_tasting(
    store: Store,
    actor: str,
    *,
    booking_code: str,
    scheduled_on: str,
    attendees: int,
    fee_cents: int = 0,
    outcome: str = "pending",
    notes: str = "",
) -> dict[str, object]:
    """Record a menu tasting held before the event day.

    A tasting on or after the event date samples nothing the
    kitchen can still change, so it refuses; the fee is exact
    cents recorded beside the booking, never folded silently
    into the invoice total.
    """
    tasting_date = timeutil.parse_date(scheduled_on, "scheduled_on")
    attendee_count = validation.require_int(
        attendees, "attendees", minimum=1, maximum=MAX_TASTING_ATTENDEES
    )
    fee = validation.require_int(fee_cents, "fee_cents", minimum=0, maximum=MAX_TASTING_FEE_CENTS)
    clean_outcome = validation.require_choice(outcome, "outcome", TASTING_OUTCOMES)
    with store.write_transaction():
        booking = banquet_bookings.get_booking(store.conn, booking_code)
        banquet_booking_changes.require_live_booking(booking, "take tastings")
        event_date = timeutil.parse_stored_datetime(str(booking["starts_at"])).date()
        if tasting_date >= event_date:
            raise ConflictError(
                f"tasting {timeutil.format_date(tasting_date)} is not before "
                f"the {timeutil.format_date(event_date)} event",
                code="tasting_not_before_event",
            )
        tasting_id = store.insert_stamped(
            actor,
            "create",
            "banquet_tasting",
            "INSERT INTO banquet_tastings(booking_id, scheduled_on, attendees, "
            "fee_cents, outcome, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                records.record_id(booking),
                timeutil.format_date(tasting_date),
                attendee_count,
                fee,
                clean_outcome,
                dc.clean_notes(notes),
            ),
            {"booking_code": booking["code"], "outcome": clean_outcome, "fee_cents": fee},
        )
    return {
        "id": tasting_id,
        "booking_code": booking_code,
        "scheduled_on": timeutil.format_date(tasting_date),
        "attendees": attendee_count,
        "fee_cents": fee,
        "outcome": clean_outcome,
        "days_before_event": (event_date - tasting_date).days,
    }
