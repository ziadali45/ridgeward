"""Commerce revenue reports: reconciliation across the trading areas.

Each area keeps its own revenue definition and its own window
basis (sale day, closing day, check-in day, service day); the
reconciliation states those definitions side by side rather
than inventing a thirteenth. For every area it shows the
stated cents before refunds, the refunds, the area's net, and
the residual ``other_cents`` -- net less stated-plus-refunds --
which is where commission, cancellation fees, late fees, and
deposit-returned money honestly live instead of being forced
into a refund column they do not belong in.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

from ridgeward import commerce_areas as areas
from ridgeward import commerce_common as cc

# One row of the reconciliation spec: area, the window basis in
# words, how to ask the area for its revenue, and which totals
# fields carry stated, refund, net, and transaction counts.
# Stated may name several fields that sum (parking's permit,
# exit, and tow money; lodge's room, charges, and fees).
_Spec = tuple[
    str,
    str,
    Callable[[sqlite3.Connection, str | None, str | None], dict[str, object]],
    tuple[str, ...],
    str | None,
    str,
    str,
]

# Banquet, spa, and tours state revenue the same way: one stated
# total, refunds, the net, and a booking count.
_BOOKING_MONEY: tuple[tuple[str, ...], str, str, str] = (
    ("total_cents",),
    "refund_cents",
    "net_cents",
    "bookings",
)

_SPECS: tuple[_Spec, ...] = (
    (
        "ticketing",
        "sold_on",
        areas.revenue_leaf(areas.ticket_reports.revenue, by="product"),
        ("paid_cents",),
        "refund_cents",
        "net_cents",
        "sales",
    ),
    (
        "retail",
        "completed_day",
        areas.revenue_leaf(areas.retail_reports.revenue, by="shop"),
        ("total_cents",),
        "refunds_cents",
        "net_total_cents",
        "sales",
    ),
    (
        "dining",
        "closed_day",
        areas.revenue_leaf(areas.dining_reports.revenue, by="venue"),
        ("total_cents",),
        None,
        "total_cents",
        "tabs",
    ),
    (
        "lodge",
        "check_in_on",
        areas.revenue_leaf(areas.lodge_revenue.revenue, grouping="property"),
        ("room_cents", "charges_cents", "fee_cents"),
        "refund_cents",
        "net_cents",
        "reservations",
    ),
    (
        "banquet",
        "starts_at",
        areas.revenue_leaf(areas.banquet_reports.revenue, grouping="space"),
        *_BOOKING_MONEY,
    ),
    (
        "spa",
        "starts_at",
        areas.revenue_leaf(areas.spa_reports.revenue, grouping="treatment"),
        *_BOOKING_MONEY,
    ),
    (
        "school",
        "starts_at",
        areas.revenue_leaf(areas.school_reports.revenue, group_by="product"),
        ("gross_cents", "cancel_fees_cents"),
        "refunds_cents",
        "net_cents",
        "bookings",
    ),
    (
        "tours",
        "departure_day",
        areas.revenue_leaf(areas.tour_reports.revenue, grouping="product"),
        *_BOOKING_MONEY,
    ),
    (
        "parking",
        "sold_exit_tow_day",
        areas.revenue_leaf(areas.parking_revenue.revenue, by="lot"),
        ("permit_cents", "base_cents", "overstay_cents", "lost_ticket_cents", "tow_fee_cents"),
        "refund_cents",
        "net_cents",
        "",
    ),
    (
        "events",
        "entered_on",
        areas.revenue_leaf(areas.event_reports.revenue, by="event"),
        ("gross_cents",),
        "refunded_cents",
        "net_cents",
        "entries",
    ),
    (
        "kids",
        "session_date",
        areas.revenue_leaf(areas.kids_revenue.revenue, grouping="programme"),
        ("total_cents",),
        "refund_cents",
        "net_cents",
        "enrolments",
    ),
)


def _area_row(
    conn: sqlite3.Connection, spec: _Spec, start: str | None, end: str | None
) -> dict[str, object]:
    """One area's reconciliation row from its own revenue totals."""
    area, basis, ask, stated_fields, refund_field, net_field, txn_field = spec
    totals = cc.totals_of(ask(conn, start, end))
    stated = sum(cc.num(totals, field) for field in stated_fields)
    refunded = cc.num(totals, refund_field) if refund_field else 0
    net = cc.num(totals, net_field)
    return {
        "area": area,
        "basis": basis,
        "transactions": cc.num(totals, txn_field) if txn_field else 0,
        "stated_cents": stated,
        "refund_cents": refunded,
        "other_cents": net - stated + refunded,
        "net_cents": net,
        "refund_bps": cc.bps(refunded, stated),
    }


def _rental_row(conn: sqlite3.Connection, start: str | None, end: str | None) -> dict[str, object]:
    """Rentals ride beside lessons: returned rentals, stated whole.

    The school revenue payload carries returned-rental money
    beside lesson money; the reconciliation splits it out so
    equipment hire is not hidden inside teaching revenue.
    """
    payload = areas.school_reports.revenue(conn, group_by="product", from_on=start, to_on=end)
    total = cc.num(payload, "rental_total_cents")
    return {
        "area": "rentals",
        "basis": "returned_at",
        "transactions": cc.num(payload, "rentals_returned"),
        "stated_cents": total,
        "refund_cents": 0,
        "other_cents": 0,
        "net_cents": total,
        "refund_bps": 0,
    }


def reconciliation(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
    area: str | None = None,
) -> dict[str, object]:
    """Every trading area's stated, refunded, other, and net cents.

    Rows foot exactly: stated less refunds plus other equals
    net, per area and in total, and each area's share of the
    combined net is stated in basis points. An area whose net
    ran negative in the window (refunds outrunning takings) is
    counted in ``attention`` so the report exits 1.
    """
    start, end = cc.window(from_on, to_on)
    only = cc.area_choice(area)
    rows = [_area_row(conn, spec, start, end) for spec in _SPECS]
    rows.insert(7, _rental_row(conn, start, end))
    if only is not None:
        rows = [row for row in rows if row["area"] == only]
    combined_net = sum(cc.num(row, "net_cents") for row in rows)
    for row in rows:
        row["share_bps"] = cc.bps(cc.num(row, "net_cents"), combined_net)
    totals = cc.row_totals(
        rows, ("transactions", "stated_cents", "refund_cents", "other_cents", "net_cents")
    )
    totals["refund_bps"] = cc.bps(totals["refund_cents"], totals["stated_cents"])
    return cc.window_payload(
        rows,
        totals,
        sum(1 for row in rows if cc.num(row, "net_cents") < 0),
        from_on=start,
        to_on=end,
    )
