"""Spa booking status: confirmation, cancellation, and no-show.

spa_bookings sells the slot; this module moves it. Confirming
re-earns the room, therapist, and treatment at move time, and
cancelling or no-showing settles the exact-cent terms -- with
a package session returned only when notice earns it -- in the
same transaction as the status change."""

from __future__ import annotations

from datetime import datetime

from ridgeward import records, stem_booking_status, timeutil, tour_common
from ridgeward.spa_booking_create import _check_slot
from ridgeward.spa_bookings import get_booking
from ridgeward.spa_common import cancellation_terms, move_status, no_show_terms
from ridgeward.spa_package_sessions import return_session
from ridgeward.spa_rooms import require_open_room
from ridgeward.spa_therapists import require_bookable_therapist
from ridgeward.spa_treatments import require_active_treatment
from ridgeward.store import Store
from ridgeward.ticketing_common import num
from ridgeward.vocab_spa import BOOKING_STATUSES, BOOKING_TRANSITIONS, PACKAGE_RETURN_HOURS


def _confirm(store: Store, booking: dict[str, object]) -> None:
    """The earned-confirmation checks, inside the write transaction."""
    treatment = require_active_treatment(store.conn, str(booking["treatment_code"]))
    room = require_open_room(store.conn, str(booking["room_code"]))
    therapist = require_bookable_therapist(
        store.conn, str(booking["therapist_code"]), str(treatment["qualification"])
    )
    starts = timeutil.parse_stored_datetime(str(booking["starts_at"]))
    ends = timeutil.parse_stored_datetime(str(booking["ends_at"]))
    _check_slot(
        store.conn,
        treatment=treatment,
        room=room,
        therapist=therapist,
        starts=starts,
        ends=ends,
        buffer=num(booking, "turnaround_minutes"),
        exclude_booking_pk=records.record_id(booking),
    )


def _settle(
    store: Store,
    booking: dict[str, object],
    actor: str,
    *,
    status: str,
    terms: dict[str, int],
    reason: str,
    at_text: str,
    return_package_session: bool,
) -> dict[str, object]:
    """Settle a booking cancelled or no-show, audited with money."""
    remaining: int | None = None
    returned = 0
    if return_package_session and booking["package_code"]:
        row = store.conn.execute(
            "SELECT package_id FROM spa_bookings WHERE id = ?", (booking["id"],)
        ).fetchone()
        if row["package_id"] is not None:
            remaining = return_session(store, actor, int(row["package_id"]))
            returned = 1
    tour_common.settle_status(
        store,
        actor,
        table="spa_bookings",
        entity="spa_booking",
        record=booking,
        status=status,
        reason=reason,
        terms=terms,
        at_text=at_text,
        extra_columns={"package_session_returned": returned},
        extra_detail={"package_session_returned": bool(returned)},
    )
    extra: dict[str, object] = dict(terms)
    if remaining is not None:
        extra["package_sessions_remaining"] = remaining
    return extra


def _cancel_booking(
    store: Store,
    actor: str,
    booking: dict[str, object],
    reason: str,
    settled_at: datetime,
    starts: datetime,
) -> dict[str, object]:
    terms = cancellation_terms(num(booking, "total_cents"), starts, settled_at)
    return _settle(
        store,
        booking,
        actor,
        status="cancelled",
        terms=terms,
        reason=reason,
        at_text=timeutil.format_datetime(settled_at),
        return_package_session=terms["hours_before"] >= PACKAGE_RETURN_HOURS,
    )


def _no_show_booking(
    store: Store,
    actor: str,
    booking: dict[str, object],
    status: str,
    reason: str,
    settled_at: datetime,
) -> dict[str, object]:
    return _settle(
        store,
        booking,
        actor,
        status=status,
        terms=no_show_terms(num(booking, "total_cents")),
        reason=reason,
        at_text=timeutil.format_datetime(settled_at),
        return_package_session=False,
    )


set_booking_status = stem_booking_status.booking_status_setter(
    get_booking,
    BOOKING_STATUSES,
    BOOKING_TRANSITIONS,
    "spa booking",
    "spa_bookings",
    move_status,
    confirm=_confirm,
    cancel=_cancel_booking,
    other=_no_show_booking,
)
