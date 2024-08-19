"""Commerce revenue specs: how each trading area states revenue.

Split from ``commerce_revenue``, which keeps the reconciliation
arithmetic. Each area keeps its own revenue definition and its
own window basis (sale day, closing day, check-in day, service
day); one spec row names the area, the basis in words, how to
ask the area for its revenue, and which totals fields carry
stated, refund, net, and transaction counts. Stated may name
several fields that sum (parking's permit, exit, and tow
money; lodge's room, charges, and fees).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

from ridgeward import commerce_areas as areas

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
        areas.revenue_leaf(areas.dining_revenue.revenue, by="venue"),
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
        areas.revenue_leaf(areas.school_revenue.revenue, group_by="product"),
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
