"""Banquet booking status moves: confirm earned, settle, complete.

Confirmation is earned -- deposit tranche paid, coordinator
assigned and active, staffing at ratio, space open, package
active, no overlap -- and cancellation settles on exact tiers
by whole days of notice against what was actually paid.
Booking changes (resize, relayout, reschedule) stay in
``banquet_booking_changes``; this module owns the status
setter those changes feed into.
"""

from __future__ import annotations

from datetime import datetime

from ridgeward import records, stem_booking_status, timeutil, tour_common
from ridgeward.banquet_booking_changes import planned_staffing
from ridgeward.banquet_booking_window import check_holds
from ridgeward.banquet_bookings import get_booking
from ridgeward.banquet_common import (
    cancellation_terms,
    move_status,
    required_staffing,
    staffing_shortfalls,
)
from ridgeward.banquet_coordinators import require_active_coordinator
from ridgeward.banquet_packages import require_active_package
from ridgeward.banquet_spaces import require_layout_capacity, require_open_space
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.ticketing_common import num
from ridgeward.vocab_banquet import BOOKING_STATUSES, BOOKING_TRANSITIONS


def _confirm(store: Store, booking: dict[str, object]) -> None:
    """The earned-confirmation checks, inside the write transaction."""
    space = require_open_space(store.conn, str(booking["space_code"]))
    require_layout_capacity(space, str(booking["layout"]), num(booking, "guests"))
    require_active_package(store.conn, str(booking["package_code"]))
    if not booking["coordinator_code"]:
        raise ConflictError(
            f"booking {booking['code']} has no coordinator assigned", code="coordinator_missing"
        )
    coordinator = require_active_coordinator(store.conn, str(booking["coordinator_code"]))
    if not booking["deposit_paid"]:
        raise ConflictError(
            f"booking {booking['code']} paid {booking['paid_cents']} of the "
            f"{booking['deposit_due_cents']} cent deposit tranche",
            code="deposit_shortfall",
        )
    planned = planned_staffing(store.conn, records.record_id(booking))
    shortfalls = staffing_shortfalls(num(booking, "guests"), planned)
    if any(shortfalls.values()):
        required = required_staffing(num(booking, "guests"))
        raise ConflictError(
            f"booking {booking['code']} staffing {planned} falls short of "
            f"the ratios {required} for {booking['guests']} guests",
            code="staffing_shortfall",
        )
    check_holds(
        store.conn,
        space=space,
        coordinator=coordinator,
        starts=timeutil.parse_stored_datetime(str(booking["starts_at"])),
        ends=timeutil.parse_stored_datetime(str(booking["ends_at"])),
        exclude_booking_pk=records.record_id(booking),
    )


def _complete_guard(booking: dict[str, object], settled_at: datetime, starts: datetime) -> None:
    if settled_at < starts:
        raise ConflictError(
            f"booking {booking['code']} cannot complete before the {booking['starts_at']} start",
            code="event_not_started",
        )


set_booking_status = stem_booking_status.booking_status_setter(
    get_booking,
    BOOKING_STATUSES,
    BOOKING_TRANSITIONS,
    "banquet booking",
    "banquet_bookings",
    move_status,
    confirm=_confirm,
    cancel=tour_common.settled_canceller(
        "banquet_bookings",
        "banquet_booking",
        lambda booking, starts, settled_at: cancellation_terms(
            num(booking, "total_cents"), num(booking, "paid_cents"), starts, settled_at
        ),
    ),
    complete_guard=_complete_guard,
)
