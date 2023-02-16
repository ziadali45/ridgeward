"""Banquet bookings: one client, one space, one event slot.

Booking snapshots the space rental and the package per-head
price and minimum, so later catalogue changes never rewrite a
booking already sold. Money is exact cents: package money is
per-head times the exact guest count, menu upgrades add
per-head times guests, and the total adds the rental. The
deposit schedule splits the total 25/50/25 exact cents.

Confirmation is earned, never asserted: first deposit tranche
paid, a member-linked coordinator assigned and active,
staffing meeting the exact server/bartender/chef ratios, the
space open and holding the guests in the chosen layout, the
package still active, and no overlapping event for space or
coordinator -- all re-checked at confirmation, so changes
since the enquiry block it. Cancellation settles on exact
tiers by whole days of notice against what was actually paid.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from ridgeward import records, timeutil, validation
from ridgeward.banquet_common import (
    booking_money,
    cancellation_terms,
    clean_guest,
    clean_notes,
    deposit_schedule,
    moment,
    move_status,
    num,
    register,
    require_no_overlap,
    require_reason,
    required_staffing,
    staffing_shortfalls,
    window_rows,
)
from ridgeward.banquet_coordinators import require_active_coordinator
from ridgeward.banquet_packages import require_active_package, require_minimum_guests
from ridgeward.banquet_spaces import get_space, require_layout_capacity, require_open_space
from ridgeward.dining_common import mapped_getter
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.vocab_banquet import (
    BOOKING_STATUSES,
    BOOKING_TRANSITIONS,
    EVENT_KINDS,
    LAYOUTS,
    MAX_EVENT_MINUTES,
    MAX_GUESTS,
)

_BOOKING_SELECT = (
    "SELECT b.*, s.code AS space_code, s.name AS space_name, s.kind AS space_kind, "
    "s.status AS space_status, p.code AS package_code, p.name AS package_name, "
    "p.kind AS package_kind, c.code AS coordinator_code, "
    "(SELECT COALESCE(SUM(pay.amount_cents), 0) FROM banquet_payments pay "
    "WHERE pay.booking_id = b.id) AS paid_cents, "
    "(SELECT COUNT(*) FROM banquet_payments pay WHERE pay.booking_id = b.id) "
    "AS payments_count, "
    "(SELECT COUNT(*) FROM banquet_menu_lines ml WHERE ml.booking_id = b.id) "
    "AS menu_lines_count, "
    "(SELECT COUNT(*) FROM banquet_tastings t WHERE t.booking_id = b.id) "
    "AS tastings_count, "
    "(SELECT COUNT(*) FROM banquet_vendors v WHERE v.booking_id = b.id) "
    "AS vendors_count, "
    "(SELECT COALESCE(SUM(v.fee_cents), 0) FROM banquet_vendors v "
    "WHERE v.booking_id = b.id) AS vendor_fees_cents, "
    "(SELECT COUNT(*) FROM banquet_milestones ms WHERE ms.booking_id = b.id) "
    "AS milestones_count, "
    "(SELECT COUNT(*) FROM banquet_milestones ms WHERE ms.booking_id = b.id "
    "AND ms.completed_at IS NULL) AS milestones_open "
    "FROM banquet_bookings b "
    "JOIN banquet_spaces s ON s.id = b.space_id "
    "JOIN banquet_packages p ON p.id = b.package_id "
    "LEFT JOIN banquet_coordinators c ON c.id = b.coordinator_id "
)
_BOOKING_FIELDS_TEXT = (
    "id code space_code space_name space_kind space_status package_code "
    "package_name package_kind coordinator_code kind client_name contact "
    "layout guests minimum_guests starts_at ends_at status status_reason "
    "rental_cents per_head_cents package_cents menu_cents total_cents "
    "paid_cents payments_count menu_lines_count tastings_count vendors_count "
    "vendor_fees_cents milestones_count milestones_open "
    "cancellation_fee_cents refund_cents invoice_status invoice_settled_at "
    "settled_at notes"
)
_BOOKING_FIELDS: tuple[str, ...] = tuple(_BOOKING_FIELDS_TEXT.split())


def _booking_dict(row: sqlite3.Row) -> dict[str, object]:
    booking = records.row_dict(row, _BOOKING_FIELDS)
    total = num(booking, "total_cents")
    paid = num(booking, "paid_cents")
    starts = timeutil.parse_stored_datetime(str(booking["starts_at"]))
    schedule = deposit_schedule(total, starts)
    booking["deposit_schedule"] = schedule
    booking["deposit_due_cents"] = schedule[0]["amount_cents"]
    booking["deposit_paid"] = paid >= int(str(schedule[0]["amount_cents"]))
    if booking["status"] == "cancelled":
        booking["balance_cents"] = max(0, num(booking, "cancellation_fee_cents") - paid)
        booking["net_cents"] = num(booking, "cancellation_fee_cents")
    else:
        booking["balance_cents"] = total - paid
        booking["net_cents"] = total
    booking["required_staffing"] = required_staffing(num(booking, "guests"))
    return booking


get_booking = mapped_getter(
    _BOOKING_SELECT + "WHERE b.code = ?", "banquet booking", "booking_not_found", _booking_dict
)


def _event_window(starts_at: str, ends_at: str) -> tuple[datetime, datetime]:
    starts = timeutil.parse_datetime(starts_at, "starts_at")
    ends = timeutil.parse_datetime(ends_at, "ends_at")
    if ends <= starts:
        raise ValidationError("ends_at must be after starts_at", code="invalid_window")
    if ends - starts > timedelta(minutes=MAX_EVENT_MINUTES):
        raise ValidationError(
            f"an event runs at most {MAX_EVENT_MINUTES} minutes", code="event_too_long"
        )
    return starts, ends


def _check_holds(
    conn: sqlite3.Connection,
    *,
    space: dict[str, object],
    coordinator: dict[str, object] | None,
    starts: datetime,
    ends: datetime,
    exclude_booking_pk: int | None = None,
) -> None:
    """Space and coordinator overlap rules for one slot."""
    require_no_overlap(
        conn,
        column="space_id",
        owner_pk=records.record_id(space),
        owner_label=f"space {space['code']}",
        starts_at=starts,
        ends_at=ends,
        exclude_booking_pk=exclude_booking_pk,
    )
    if coordinator is not None:
        require_no_overlap(
            conn,
            column="coordinator_id",
            owner_pk=records.record_id(coordinator),
            owner_label=f"coordinator {coordinator['code']}",
            starts_at=starts,
            ends_at=ends,
            exclude_booking_pk=exclude_booking_pk,
        )


def create_booking(
    store: Store,
    actor: str,
    *,
    code: str,
    space_code: str,
    package_code: str,
    client_name: str,
    starts_at: str,
    ends_at: str,
    kind: str = "wedding",
    layout: str = "seated",
    guests: int,
    coordinator_code: str | None = None,
    contact: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "booking code")
    client = clean_guest(client_name)
    clean_kind = validation.require_choice(kind, "kind", EVENT_KINDS)
    clean_layout = validation.require_choice(layout, "layout", LAYOUTS)
    guest_count = validation.require_int(guests, "guests", minimum=1, maximum=MAX_GUESTS)
    starts, ends = _event_window(starts_at, ends_at)
    with store.write_transaction():
        space = require_open_space(store.conn, space_code)
        require_layout_capacity(space, clean_layout, guest_count)
        package = require_active_package(store.conn, package_code)
        require_minimum_guests(package, guest_count)
        coordinator = (
            require_active_coordinator(store.conn, coordinator_code) if coordinator_code else None
        )
        _check_holds(
            store.conn, space=space, coordinator=coordinator, starts=starts, ends=ends
        )
        money = booking_money(num(space, "rental_cents"), num(package, "per_head_cents"), guest_count)
        register(
            store,
            actor,
            "booking",
            clean_code,
            sql=(
                "INSERT INTO banquet_bookings(code, space_id, package_id, "
                "coordinator_id, kind, client_name, contact, layout, guests, "
                "minimum_guests, starts_at, ends_at, status, rental_cents, "
                "per_head_cents, package_cents, menu_cents, total_cents, "
                "notes, created_at, updated_at) VALUES "
                "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'enquiry', ?, ?, ?, 0, ?, ?, ?, ?)"
            ),
            values=(
                clean_code,
                records.record_id(space),
                records.record_id(package),
                records.record_id(coordinator) if coordinator else None,
                clean_kind,
                client,
                validation.optional_text(contact, "contact", max_length=120),
                clean_layout,
                guest_count,
                num(package, "minimum_guests"),
                timeutil.format_datetime(starts),
                timeutil.format_datetime(ends),
                money["rental_cents"],
                money["per_head_cents"],
                money["package_cents"],
                money["total_cents"],
                clean_notes(notes),
            ),
        )
    return get_booking(store.conn, clean_code)


def list_bookings(
    conn: sqlite3.Connection,
    *,
    space_code: str | None = None,
    package_code: str | None = None,
    coordinator_code: str | None = None,
    status: str | None = None,
    kind: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    from ridgeward.banquet_coordinators import get_coordinator
    from ridgeward.banquet_packages import get_package

    rows = window_rows(
        conn,
        _BOOKING_SELECT,
        equals=(
            ("b.space_id", records.record_id(get_space(conn, space_code)) if space_code else None),
            (
                "b.package_id",
                records.record_id(get_package(conn, package_code)) if package_code else None,
            ),
            (
                "b.coordinator_id",
                records.record_id(get_coordinator(conn, coordinator_code))
                if coordinator_code
                else None,
            ),
            ("b.status", validation.optional_choice(status, "status", BOOKING_STATUSES)),
            ("b.kind", validation.optional_choice(kind, "kind", EVENT_KINDS)),
        ),
        date_column="b.starts_at",
        from_on=from_on,
        to_on=to_on,
        order_by="b.starts_at, b.code",
        search=search,
        search_columns=("b.code", "b.client_name"),
    )
    return [_booking_dict(row) for row in rows]


def planned_staffing(conn: sqlite3.Connection, booking_pk: int) -> dict[str, int]:
    """The staffing plan recorded for one booking, zeros if none."""
    row = conn.execute(
        "SELECT servers, bartenders, chefs FROM banquet_staffing WHERE booking_id = ?",
        (booking_pk,),
    ).fetchone()
    if row is None:
        return {"servers": 0, "bartenders": 0, "chefs": 0}
    return {role: int(row[role]) for role in ("servers", "bartenders", "chefs")}


def _require_live(booking: dict[str, object], action: str) -> None:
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
        _require_live(booking, "be updated")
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
            from ridgeward.banquet_coordinators import get_coordinator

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
                "the event window must be positive and within "
                f"{MAX_EVENT_MINUTES} minutes",
                code="invalid_window",
            )
        _check_holds(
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
            {"code": booking["code"], "fields": sorted(updates), "total_cents": money["total_cents"]},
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
            f"booking {booking['code']} has no coordinator assigned",
            code="coordinator_missing",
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
    _check_holds(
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
