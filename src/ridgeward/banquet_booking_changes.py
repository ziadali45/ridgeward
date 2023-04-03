"""Banquet booking changes: resize, confirm earned, settle.

Guest, layout, coordinator, and window changes re-earn the
capacity, minimum, and overlap rules and re-derive package
and menu money from the snapshotted per-head prices in one
write transaction. Confirmation is earned -- deposit tranche
paid, coordinator assigned and active, staffing at ratio,
space open, package active, no overlap -- and cancellation
settles on exact tiers by whole days of notice against what
was actually paid. Creation and listing live in
``banquet_bookings``; this module owns every later move.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import records, timeutil, validation
from ridgeward.banquet_bookings import check_holds, get_booking
from ridgeward.banquet_common import (
    booking_money,
    cancellation_terms,
    move_status,
    required_staffing,
    staffing_shortfalls,
)
from ridgeward.banquet_coordinators import get_coordinator, require_active_coordinator
from ridgeward.banquet_packages import require_active_package
from ridgeward.banquet_spaces import get_space, require_layout_capacity, require_open_space
from ridgeward.dining_common import (
    clean_notes,
    moment,
    require_reason,
)
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.ticketing_common import num
from ridgeward.vocab_banquet import (
    BOOKING_STATUSES,
    BOOKING_TRANSITIONS,
    LAYOUTS,
    MAX_EVENT_MINUTES,
    MAX_GUESTS,
)


def planned_staffing(conn: sqlite3.Connection, booking_pk: int) -> dict[str, int]:
    """The staffing plan recorded for one booking, zeros if none."""
    row = conn.execute(
        "SELECT servers, bartenders, chefs FROM banquet_staffing WHERE booking_id = ?",
        (booking_pk,),
    ).fetchone()
    if row is None:
        return {"servers": 0, "bartenders": 0, "chefs": 0}
    return {role: int(row[role]) for role in ("servers", "bartenders", "chefs")}


def require_live_booking(booking: dict[str, object], action: str) -> None:
    if booking["status"] not in ("enquiry", "confirmed"):
        raise ConflictError(
            f"booking {booking['code']} is {booking['status']} and cannot {action}",
            code="booking_not_live",
        )


def update_booking(
    store: Store,
    actor: str,
    booking_code: str,
    *,
    guests: int | None = None,
    layout: str | None = None,
    coordinator_code: str | None = None,
    starts_at: str | None = None,
    ends_at: str | None = None,
    contact: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Resize, relayout, reassign, or reschedule a live booking.

    Guest and layout changes re-earn capacity and the package
    minimum, and package plus menu money re-derives from the
    snapshotted per-head prices in the same transaction, so
    the total and deposit schedule move to the cent with the
    guest count. Rescheduling re-earns the space and
    coordinator holds. Space, package, and kind are identity.
    """
    if all(
        value is None
        for value in (guests, layout, coordinator_code, starts_at, ends_at, contact, notes)
    ):
        raise ValidationError("nothing to update", code="no_changes")
    with store.write_transaction():
        booking = get_booking(store.conn, booking_code)
        require_live_booking(booking, "be updated")
        new_guests = (
            validation.require_int(guests, "guests", minimum=1, maximum=MAX_GUESTS)
            if guests is not None
            else num(booking, "guests")
        )
        new_layout = (
            validation.require_choice(layout, "layout", LAYOUTS)
            if layout is not None
            else str(booking["layout"])
        )
        if new_guests < num(booking, "minimum_guests"):
            raise ConflictError(
                f"package {booking['package_code']} serves at least "
                f"{booking['minimum_guests']} guests, booking would have {new_guests}",
                code="below_minimum_guests",
            )
        space = get_space(store.conn, str(booking["space_code"]))
        require_layout_capacity(space, new_layout, new_guests)
        coordinator = None
        if coordinator_code is not None:
            coordinator = require_active_coordinator(store.conn, coordinator_code)
        elif booking["coordinator_code"]:
            coordinator = get_coordinator(store.conn, str(booking["coordinator_code"]))
        starts = (
            timeutil.parse_datetime(starts_at, "starts_at")
            if starts_at is not None
            else timeutil.parse_stored_datetime(str(booking["starts_at"]))
        )
        ends = (
            timeutil.parse_datetime(ends_at, "ends_at")
            if ends_at is not None
            else timeutil.parse_stored_datetime(str(booking["ends_at"]))
        )
        if ends <= starts or ends - starts > timedelta(minutes=MAX_EVENT_MINUTES):
            raise ValidationError(
                f"the event window must be positive and within {MAX_EVENT_MINUTES} minutes",
                code="invalid_window",
            )
        check_holds(
            store.conn,
            space=space,
            coordinator=coordinator,
            starts=starts,
            ends=ends,
            exclude_booking_pk=records.record_id(booking),
        )
        menu_row = store.conn.execute(
            "SELECT COALESCE(SUM(per_head_cents), 0) AS per_head FROM banquet_menu_lines "
            "WHERE booking_id = ?",
            (records.record_id(booking),),
        ).fetchone()
        menu_cents = int(menu_row["per_head"]) * new_guests
        money = booking_money(
            num(booking, "rental_cents"), num(booking, "per_head_cents"), new_guests, menu_cents
        )
        if money["total_cents"] < num(booking, "paid_cents"):
            raise ConflictError(
                f"booking {booking['code']} already paid {booking['paid_cents']} cents, "
                f"above the new total {money['total_cents']}",
                code="total_below_paid",
            )
        updates: dict[str, object] = {
            "guests": new_guests,
            "layout": new_layout,
            "starts_at": timeutil.format_datetime(starts),
            "ends_at": timeutil.format_datetime(ends),
            "package_cents": money["package_cents"],
            "menu_cents": menu_cents,
            "total_cents": money["total_cents"],
        }
        if coordinator is not None:
            updates["coordinator_id"] = records.record_id(coordinator)
        if contact is not None:
            updates["contact"] = validation.optional_text(contact, "contact", max_length=120)
        if notes is not None:
            updates["notes"] = clean_notes(notes)
        assignments = ", ".join(f"{key} = ?" for key in updates)
        store.execute_audited(
            actor,
            "update",
            "banquet_booking",
            records.record_id(booking),
            f"UPDATE banquet_bookings SET {assignments}, updated_at = ? WHERE id = ?",
            (*updates.values(), timeutil.now_stamp(), records.record_id(booking)),
            {
                "code": booking["code"],
                "fields": sorted(updates),
                "total_cents": money["total_cents"],
            },
        )
        # Menu lines snapshot the guest count they price against.
        store.conn.execute(
            "UPDATE banquet_menu_lines SET guests = ?, "
            "total_cents = per_head_cents * ?, updated_at = ? WHERE booking_id = ?",
            (new_guests, new_guests, timeutil.now_stamp(), records.record_id(booking)),
        )
    return get_booking(store.conn, booking_code)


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


def set_booking_status(
    store: Store,
    actor: str,
    code: str,
    status: str,
    *,
    settled_at_text: str | None = None,
    reason: str | None = None,
) -> dict[str, object]:
    """Confirm earned, complete, or cancel on the exact tier.

    Cancellation always states why and settles against what
    was paid; completing settles only from ``confirmed`` and
    only once the event has started, so an enquiry is never
    completed by assertion.
    """
    clean_status = validation.require_choice(status, "status", BOOKING_STATUSES)
    clean_reason = (
        require_reason(reason, f"move a booking to {clean_status}")
        if clean_status == "cancelled"
        else validation.optional_text(reason, "reason", max_length=300)
    )
    settled_at = moment(settled_at_text, "at")
    extra: dict[str, object] = {}
    with store.write_transaction():
        booking = get_booking(store.conn, code)
        records.require_transition(BOOKING_TRANSITIONS, booking, clean_status, "banquet booking")
        starts = timeutil.parse_stored_datetime(str(booking["starts_at"]))
        if clean_status == "confirmed":
            _confirm(store, booking)
            move_status(store, actor, "booking", booking, clean_status, clean_reason)
        elif clean_status == "completed":
            if settled_at < starts:
                raise ConflictError(
                    f"booking {booking['code']} cannot complete before "
                    f"the {booking['starts_at']} start",
                    code="event_not_started",
                )
            move_status(store, actor, "booking", booking, clean_status, clean_reason)
            store.conn.execute(
                "UPDATE banquet_bookings SET settled_at = ? WHERE id = ?",
                (timeutil.format_datetime(settled_at), booking["id"]),
            )
        else:  # cancelled
            if settled_at >= starts:
                raise ConflictError(
                    f"booking {booking['code']} cannot cancel at or after "
                    f"the {booking['starts_at']} start",
                    code="cancellation_after_start",
                )
            terms = cancellation_terms(
                num(booking, "total_cents"), num(booking, "paid_cents"), starts, settled_at
            )
            store.execute_audited(
                actor,
                "status",
                "banquet_booking",
                records.record_id(booking),
                "UPDATE banquet_bookings SET status = 'cancelled', status_reason = ?, "
                "cancellation_fee_cents = ?, refund_cents = ?, settled_at = ?, "
                "updated_at = ? WHERE id = ?",
                (
                    clean_reason,
                    terms["cancellation_fee_cents"],
                    terms["refund_cents"],
                    timeutil.format_datetime(settled_at),
                    timeutil.now_stamp(),
                    records.record_id(booking),
                ),
                {
                    "code": booking["code"],
                    "from": booking["status"],
                    "to": "cancelled",
                    "reason": clean_reason,
                    "cancellation_fee_cents": terms["cancellation_fee_cents"],
                    "refund_cents": terms["refund_cents"],
                },
            )
            extra = dict(terms)
    settled = get_booking(store.conn, code)
    settled.update(extra)
    return settled
