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

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, tour_common, validation
from ridgeward.banquet_common import (
    booking_money,
    deposit_schedule,
    register,
    required_staffing,
)
from ridgeward.banquet_coordinators import require_active_coordinator
from ridgeward.banquet_packages import require_active_package, require_minimum_guests
from ridgeward.banquet_spaces import get_space, require_layout_capacity, require_open_space
from ridgeward.errors import ValidationError
from ridgeward.store import Store
from ridgeward.ticketing_common import num
from ridgeward.tour_common import window_rows
from ridgeward.vocab_banquet import (
    BOOKING_OCCUPYING_STATUSES,
    BOOKING_STATUSES,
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


get_booking = dc.mapped_getter(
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


def check_holds(
    conn: sqlite3.Connection,
    *,
    space: dict[str, object],
    coordinator: dict[str, object] | None,
    starts: datetime,
    ends: datetime,
    exclude_booking_pk: int | None = None,
) -> None:
    """Space and coordinator overlap rules for one slot."""
    tour_common.require_no_overlap(
        conn,
        table="banquet_bookings",
        column="space_id",
        owner_pk=records.record_id(space),
        owner_label=f"space {space['code']}",
        starts_at=starts,
        ends_at=ends,
        occupying=BOOKING_OCCUPYING_STATUSES,
        error_code="banquet_overlap",
        exclude_booking_pk=exclude_booking_pk,
    )
    if coordinator is not None:
        tour_common.require_no_overlap(
            conn,
            table="banquet_bookings",
            column="coordinator_id",
            owner_pk=records.record_id(coordinator),
            owner_label=f"coordinator {coordinator['code']}",
            starts_at=starts,
            ends_at=ends,
            occupying=BOOKING_OCCUPYING_STATUSES,
            error_code="banquet_overlap",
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
    client = dc.clean_guest(client_name)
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
        check_holds(store.conn, space=space, coordinator=coordinator, starts=starts, ends=ends)
        money = booking_money(
            num(space, "rental_cents"), num(package, "per_head_cents"), guest_count
        )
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
                dc.clean_notes(notes),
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
