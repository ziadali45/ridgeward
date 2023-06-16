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
from datetime import timedelta

from ridgeward import (
    banquet_reports,
    dining_reports,
    event_reports,
    kids_reports,
    lodge_reports,
    parking_reports,
    retail_reports,
    school_reports,
    spa_reports,
    ticket_reports,
    timeutil,
    tour_reports,
    validation,
)
from ridgeward import commerce_common as cc
from ridgeward.errors import ValidationError
from ridgeward.vocab_commerce import AGE_BUCKETS, AREAS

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

_SPECS: tuple[_Spec, ...] = (
    (
        "ticketing",
        "sold_on",
        lambda conn, a, b: ticket_reports.revenue(conn, by="product", from_on=a, to_on=b),
        ("paid_cents",),
        "refund_cents",
        "net_cents",
        "sales",
    ),
    (
        "retail",
        "completed_day",
        lambda conn, a, b: retail_reports.revenue(conn, by="shop", from_on=a, to_on=b),
        ("total_cents",),
        "refunds_cents",
        "net_total_cents",
        "sales",
    ),
    (
        "dining",
        "closed_day",
        lambda conn, a, b: dining_reports.revenue(conn, by="venue", from_on=a, to_on=b),
        ("total_cents",),
        None,
        "total_cents",
        "tabs",
    ),
    (
        "lodge",
        "check_in_on",
        lambda conn, a, b: lodge_reports.revenue(conn, grouping="property", from_on=a, to_on=b),
        ("room_cents", "charges_cents", "fee_cents"),
        "refund_cents",
        "net_cents",
        "reservations",
    ),
    (
        "banquet",
        "starts_at",
        lambda conn, a, b: banquet_reports.revenue(conn, grouping="space", from_on=a, to_on=b),
        ("total_cents",),
        "refund_cents",
        "net_cents",
        "bookings",
    ),
    (
        "spa",
        "starts_at",
        lambda conn, a, b: spa_reports.revenue(conn, grouping="treatment", from_on=a, to_on=b),
        ("total_cents",),
        "refund_cents",
        "net_cents",
        "bookings",
    ),
    (
        "school",
        "starts_at",
        lambda conn, a, b: school_reports.revenue(conn, group_by="product", from_on=a, to_on=b),
        ("gross_cents", "cancel_fees_cents"),
        "refunds_cents",
        "net_cents",
        "bookings",
    ),
    (
        "tours",
        "departure_day",
        lambda conn, a, b: tour_reports.revenue(conn, grouping="product", from_on=a, to_on=b),
        ("total_cents",),
        "refund_cents",
        "net_cents",
        "bookings",
    ),
    (
        "parking",
        "sold_exit_tow_day",
        lambda conn, a, b: parking_reports.revenue(conn, by="lot", from_on=a, to_on=b),
        ("permit_cents", "base_cents", "overstay_cents", "lost_ticket_cents", "tow_fee_cents"),
        "refund_cents",
        "net_cents",
        "",
    ),
    (
        "events",
        "entered_on",
        lambda conn, a, b: event_reports.revenue(conn, by="event", from_on=a, to_on=b),
        ("gross_cents",),
        "refunded_cents",
        "net_cents",
        "entries",
    ),
    (
        "kids",
        "session_date",
        lambda conn, a, b: kids_reports.revenue(conn, grouping="programme", from_on=a, to_on=b),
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


def _rental_row(
    conn: sqlite3.Connection, start: str | None, end: str | None
) -> dict[str, object]:
    """Rentals ride beside lessons: returned rentals, stated whole.

    The school revenue payload carries returned-rental money
    beside lesson money; the reconciliation splits it out so
    equipment hire is not hidden inside teaching revenue.
    """
    payload = school_reports.revenue(conn, group_by="product", from_on=start, to_on=end)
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
    totals = {
        field: sum(cc.num(row, field) for row in rows)
        for field in ("transactions", "stated_cents", "refund_cents", "other_cents", "net_cents")
    }
    totals["refund_bps"] = cc.bps(totals["refund_cents"], totals["stated_cents"])
    return {
        "from_on": start,
        "to_on": end,
        "rows": rows,
        "totals": totals,
        "attention": sum(1 for row in rows if cc.num(row, "net_cents") < 0),
    }


# Refund events per area: area, the date the refund was paid
# back on, and a query returning (refund_day, cents) rows.
# Dining comps and rental damage are not refunds and never
# appear here; those areas state zero rather than borrowing a
# neighbouring concept.
_REFUND_SOURCES: tuple[tuple[str, str, str], ...] = (
    (
        "ticketing",
        "refunded_on",
        "SELECT refunded_on AS day, refund_cents AS cents FROM ticket_sales "
        "WHERE refund_cents > 0 AND refunded_on IS NOT NULL",
    ),
    (
        "retail",
        "returned_at",
        "SELECT date(returned_at) AS day, refund_cents AS cents FROM retail_returns "
        "WHERE refund_cents > 0",
    ),
    ("dining", "none", ""),
    (
        "lodge",
        "settled_at",
        "SELECT date(settled_at) AS day, refund_cents AS cents FROM lodge_reservations "
        "WHERE refund_cents > 0 AND settled_at IS NOT NULL",
    ),
    (
        "banquet",
        "settled_at",
        "SELECT date(settled_at) AS day, refund_cents AS cents FROM banquet_bookings "
        "WHERE refund_cents > 0 AND settled_at IS NOT NULL",
    ),
    (
        "spa",
        "settled_at",
        "SELECT date(settled_at) AS day, refund_cents AS cents FROM spa_bookings "
        "WHERE refund_cents > 0 AND settled_at IS NOT NULL",
    ),
    (
        "school",
        "cancelled_at",
        "SELECT date(cancelled_at) AS day, refund_cents AS cents FROM lesson_bookings "
        "WHERE refund_cents > 0 AND cancelled_at IS NOT NULL",
    ),
    ("rentals", "none", ""),
    (
        "tours",
        "settled_at",
        "SELECT date(settled_at) AS day, refund_cents AS cents FROM tour_bookings "
        "WHERE refund_cents > 0 AND settled_at IS NOT NULL",
    ),
    (
        "parking",
        "refunded_on",
        "SELECT refunded_on AS day, refund_cents AS cents FROM parking_permits "
        "WHERE refund_cents > 0 AND refunded_on IS NOT NULL",
    ),
    (
        "events",
        "withdrawn_on",
        "SELECT withdrawn_on AS day, fee_refunded_cents AS cents FROM event_entries "
        "WHERE fee_refunded_cents > 0 AND withdrawn_on IS NOT NULL",
    ),
    (
        "kids",
        "cancelled_at",
        "SELECT date(cancelled_at) AS day, refund_cents AS cents FROM kids_enrolments "
        "WHERE refund_cents > 0 AND cancelled_at IS NOT NULL",
    ),
)


def refund_ageing(
    conn: sqlite3.Connection,
    *,
    as_of: str | None = None,
    area: str | None = None,
) -> dict[str, object]:
    """Refunds paid back, aged from the day each was refunded.

    Buckets are 0-7, 8-30, 31-90, and 91-plus days old at the
    anchor. A refund dated after the anchor still counts, in
    the youngest bucket, so the report always foots to the
    refund money the areas recorded. Refunds older than
    ninety days are the attention count: money given back that
    long ago should already have been explained.
    """
    anchor = cc.as_of_day(as_of)
    only = cc.area_choice(area)
    rows: list[dict[str, object]] = []
    combined = cc.blank_buckets(AGE_BUCKETS)
    attention = 0
    for name, basis, sql in _REFUND_SOURCES:
        if only is not None and name != only:
            continue
        buckets = cc.blank_buckets(AGE_BUCKETS)
        refunds = 0
        refunded = 0
        oldest = 0
        if sql:
            for event in cc.query(conn, sql):
                age = (anchor - timeutil.parse_stored_date(str(event["day"]))).days
                cents = int(event["cents"])
                label = cc.age_bucket(age)
                buckets[label]["count"] += 1
                buckets[label]["cents"] += cents
                combined[label]["count"] += 1
                combined[label]["cents"] += cents
                refunds += 1
                refunded += cents
                oldest = max(oldest, age)
                attention += 1 if age > 90 else 0
        rows.append(
            {
                "area": name,
                "basis": basis,
                "refunds": refunds,
                "refund_cents": refunded,
                "oldest_days": oldest,
                "buckets": cc.bucket_rows(buckets),
            }
        )
    return {
        "as_of": cc.day_text(anchor),
        "rows": rows,
        "totals": {
            "refunds": sum(cc.num(row, "refunds") for row in rows),
            "refund_cents": sum(cc.num(row, "refund_cents") for row in rows),
            "buckets": cc.bucket_rows(combined),
        },
        "attention": attention,
    }


# Discount bases per area: which revenue totals fields form
# the undiscounted base, and which field is the give-away.
# Dining comps are its discount; areas with no discount
# concept state a zero base rather than a borrowed one.
_DISCOUNT_FIELDS: dict[str, tuple[tuple[str, ...], str | None]] = {
    "ticketing": (("list_price_cents",), "discount_cents"),
    "retail": (("gross_cents",), "discount_cents"),
    "dining": (("subtotal_cents",), "comp_cents"),
    "lodge": ((), None),
    "banquet": ((), None),
    "spa": (("gross_cents",), "discount_cents"),
    "school": ((), None),
    "tours": (("gross_cents",), "discount_cents"),
    "parking": ((), None),
    "events": ((), None),
    "kids": (("gross_cents",), "discount_cents"),
}


def discount_leakage(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
    threshold_bps: int = 2000,
) -> dict[str, object]:
    """Discounts and comps as basis points of the undiscounted base.

    The base is each area's own pre-discount figure (list
    price, shelf gross, tab subtotal) over the same window
    the reconciliation uses. An area leaking more than the
    threshold -- twenty percent by default -- is counted in
    ``attention`` so a quiet discount creep exits 1.
    """
    threshold = validation.require_int(threshold_bps, "threshold_bps", minimum=0, maximum=10_000)
    start, end = cc.window(from_on, to_on)
    rows: list[dict[str, object]] = []
    for spec in _SPECS:
        area = spec[0]
        base_fields, discount_field = _DISCOUNT_FIELDS[area]
        totals = cc.totals_of(spec[2](conn, start, end))
        base = sum(cc.num(totals, field) for field in base_fields)
        given = cc.num(totals, discount_field) if discount_field else 0
        rows.append(
            {
                "area": area,
                "basis": spec[1] if discount_field else "none",
                "base_cents": base,
                "discount_cents": given,
                "kept_cents": base - given,
                "discount_bps": cc.bps(given, base),
                "over_threshold": cc.bps(given, base) > threshold,
            }
        )
    rows.insert(
        7,
        {
            "area": "rentals",
            "basis": "none",
            "base_cents": 0,
            "discount_cents": 0,
            "kept_cents": 0,
            "discount_bps": 0,
            "over_threshold": False,
        },
    )
    base_total = sum(cc.num(row, "base_cents") for row in rows)
    given_total = sum(cc.num(row, "discount_cents") for row in rows)
    return {
        "from_on": start,
        "to_on": end,
        "threshold_bps": threshold,
        "rows": rows,
        "totals": {
            "base_cents": base_total,
            "discount_cents": given_total,
            "kept_cents": base_total - given_total,
            "discount_bps": cc.bps(given_total, base_total),
        },
        "attention": sum(1 for row in rows if row["over_threshold"]),
    }


# Cancellation cohorts per area: service-date window, then
# bookings, cancellations, no-shows, fees kept, refunds paid.
# Ticketing and parking lose a sale by refund, retail by void,
# events by withdrawal; each is named for what it is in the
# basis rather than relabelled a cancellation it never was.
_CANCEL_SOURCES: tuple[tuple[str, str, str], ...] = (
    (
        "ticketing",
        "sold_on_refunded",
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(refunded_on IS NOT NULL), 0) AS cancelled, "
        "0 AS no_shows, 0 AS fee_cents, COALESCE(SUM(refund_cents), 0) AS refund_cents "
        "FROM ticket_sales WHERE (? IS NULL OR sold_on >= ?) AND (? IS NULL OR sold_on <= ?)",
    ),
    (
        "retail",
        "opened_at_voided",
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(status = 'voided'), 0) AS cancelled, "
        "0 AS no_shows, 0 AS fee_cents, 0 AS refund_cents FROM retail_sales "
        "WHERE (? IS NULL OR date(opened_at) >= ?) AND (? IS NULL OR date(opened_at) <= ?)",
    ),
    (
        "dining",
        "starts_at",
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(status = 'no_show'), 0) AS no_shows, 0 AS fee_cents, "
        "0 AS refund_cents FROM dining_reservations "
        "WHERE (? IS NULL OR date(starts_at) >= ?) AND (? IS NULL OR date(starts_at) <= ?)",
    ),
    (
        "lodge",
        "check_in_on",
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(status = 'no_show'), 0) AS no_shows, "
        "COALESCE(SUM(cancellation_fee_cents), 0) AS fee_cents, "
        "COALESCE(SUM(refund_cents), 0) AS refund_cents FROM lodge_reservations "
        "WHERE (? IS NULL OR check_in_on >= ?) AND (? IS NULL OR check_in_on <= ?)",
    ),
    (
        "banquet",
        "starts_at",
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(status = 'cancelled'), 0) AS cancelled, "
        "0 AS no_shows, COALESCE(SUM(cancellation_fee_cents), 0) AS fee_cents, "
        "COALESCE(SUM(refund_cents), 0) AS refund_cents FROM banquet_bookings "
        "WHERE (? IS NULL OR date(starts_at) >= ?) AND (? IS NULL OR date(starts_at) <= ?)",
    ),
    (
        "spa",
        "starts_at",
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(status = 'no_show'), 0) AS no_shows, "
        "COALESCE(SUM(cancellation_fee_cents), 0) AS fee_cents, "
        "COALESCE(SUM(refund_cents), 0) AS refund_cents FROM spa_bookings "
        "WHERE (? IS NULL OR date(starts_at) >= ?) AND (? IS NULL OR date(starts_at) <= ?)",
    ),
    (
        "school",
        "starts_at",
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(status = 'no_show'), 0) AS no_shows, "
        "COALESCE(SUM(cancel_fee_cents), 0) AS fee_cents, "
        "COALESCE(SUM(refund_cents), 0) AS refund_cents FROM lesson_bookings "
        "WHERE (? IS NULL OR date(starts_at) >= ?) AND (? IS NULL OR date(starts_at) <= ?)",
    ),
    ("rentals", "none", ""),
    (
        "tours",
        "departure_day",
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(b.status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(b.status = 'no_show'), 0) AS no_shows, "
        "COALESCE(SUM(b.cancellation_fee_cents), 0) AS fee_cents, "
        "COALESCE(SUM(b.refund_cents), 0) AS refund_cents FROM tour_bookings b "
        "JOIN tour_departures t ON t.id = b.departure_id "
        "WHERE (? IS NULL OR date(t.starts_at) >= ?) AND (? IS NULL OR date(t.starts_at) <= ?)",
    ),
    (
        "parking",
        "sold_on_refunded",
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(status = 'refunded'), 0) AS cancelled, "
        "0 AS no_shows, 0 AS fee_cents, COALESCE(SUM(refund_cents), 0) AS refund_cents "
        "FROM parking_permits WHERE (? IS NULL OR sold_on >= ?) AND (? IS NULL OR sold_on <= ?)",
    ),
    (
        "events",
        "entered_on_withdrawn",
        "SELECT COUNT(*) AS bookings, "
        "COALESCE(SUM(status IN ('withdrawn', 'refunded')), 0) AS cancelled, "
        "0 AS no_shows, 0 AS fee_cents, "
        "COALESCE(SUM(fee_refunded_cents), 0) AS refund_cents FROM event_entries "
        "WHERE (? IS NULL OR entered_on >= ?) AND (? IS NULL OR entered_on <= ?)",
    ),
    (
        "kids",
        "session_date",
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(status = 'cancelled'), 0) AS cancelled, "
        "0 AS no_shows, COALESCE(SUM(cancellation_fee_cents), 0) AS fee_cents, "
        "COALESCE(SUM(refund_cents), 0) AS refund_cents FROM kids_enrolments "
        "WHERE (? IS NULL OR session_date >= ?) AND (? IS NULL OR session_date <= ?)",
    ),
)


def cancellation(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
    threshold_bps: int = 3000,
) -> dict[str, object]:
    """Bookings lost to cancellation and no-show, by service cohort.

    ``lost_bps`` is cancellations plus no-shows over bookings
    whose service fell in the window; ``fee_recovery_bps`` is
    fees kept over fees plus refunds, the share of the lost
    money the house actually held. An area losing more than
    the threshold of its bookings exits 1.
    """
    threshold = validation.require_int(threshold_bps, "threshold_bps", minimum=0, maximum=10_000)
    start, end = cc.window(from_on, to_on)
    rows: list[dict[str, object]] = []
    for area, basis, sql in _CANCEL_SOURCES:
        figures = {"bookings": 0, "cancelled": 0, "no_shows": 0, "fee_cents": 0, "refund_cents": 0}
        if sql:
            found = cc.query(conn, sql, (start, start, end, end))[0]
            figures = {field: int(found[field]) for field in figures}
        lost = figures["cancelled"] + figures["no_shows"]
        rows.append(
            {
                "area": area,
                "basis": basis,
                **figures,
                "lost": lost,
                "lost_bps": cc.bps(lost, figures["bookings"]),
                "fee_recovery_bps": cc.bps(
                    figures["fee_cents"], figures["fee_cents"] + figures["refund_cents"]
                ),
                "over_threshold": cc.bps(lost, figures["bookings"]) > threshold,
            }
        )
    totals = {
        field: sum(cc.num(row, field) for row in rows)
        for field in ("bookings", "cancelled", "no_shows", "lost", "fee_cents", "refund_cents")
    }
    totals["lost_bps"] = cc.bps(totals["lost"], totals["bookings"])
    totals["fee_recovery_bps"] = cc.bps(
        totals["fee_cents"], totals["fee_cents"] + totals["refund_cents"]
    )
    return {
        "from_on": start,
        "to_on": end,
        "threshold_bps": threshold,
        "rows": rows,
        "totals": totals,
        "attention": sum(1 for row in rows if row["over_threshold"]),
    }


# Payment ledgers: the four areas that record how money
# arrived. Ticketing, spa, tours, school, parking, events,
# and kids state amounts without a method, so they cannot
# join a method mix and are named as absent in the payload.
_PAYMENT_SOURCES: tuple[tuple[str, str, str], ...] = (
    (
        "retail",
        "paid_at",
        "SELECT method, COUNT(*) AS payments, SUM(amount_cents) AS cents "
        "FROM retail_sale_payments WHERE (? IS NULL OR date(paid_at) >= ?) "
        "AND (? IS NULL OR date(paid_at) <= ?) GROUP BY method",
    ),
    (
        "dining",
        "paid_at",
        "SELECT method, COUNT(*) AS payments, SUM(amount_cents) AS cents "
        "FROM dining_tab_payments WHERE (? IS NULL OR date(paid_at) >= ?) "
        "AND (? IS NULL OR date(paid_at) <= ?) GROUP BY method",
    ),
    (
        "lodge",
        "created_at",
        "SELECT method, COUNT(*) AS payments, SUM(amount_cents) AS cents "
        "FROM lodge_folio_payments WHERE (? IS NULL OR date(created_at) >= ?) "
        "AND (? IS NULL OR date(created_at) <= ?) GROUP BY method",
    ),
    (
        "banquet",
        "paid_on",
        "SELECT method, COUNT(*) AS payments, SUM(amount_cents) AS cents "
        "FROM banquet_payments WHERE (? IS NULL OR paid_on >= ?) "
        "AND (? IS NULL OR paid_on <= ?) GROUP BY method",
    ),
)


def payment_mix(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
    cash_threshold_bps: int = 5000,
) -> dict[str, object]:
    """How recorded payments arrived, by method and by area.

    Only retail, dining, lodge, and banquet keep a payment
    ledger with a method; the mix states that coverage plainly
    instead of pretending to be resort-wide. Cash above the
    threshold share of recorded cents exits 1: a cash-heavy
    till is a control question, not just a statistic.
    """
    threshold = validation.require_int(
        cash_threshold_bps, "cash_threshold_bps", minimum=0, maximum=10_000
    )
    start, end = cc.window(from_on, to_on)
    by_method: dict[str, dict[str, int]] = {}
    rows: list[dict[str, object]] = []
    for area, basis, sql in _PAYMENT_SOURCES:
        for found in cc.query(conn, sql, (start, start, end, end)):
            method = str(found["method"])
            payments = int(found["payments"])
            cents = int(found["cents"])
            bucket = by_method.setdefault(method, {"payments": 0, "cents": 0})
            bucket["payments"] += payments
            bucket["cents"] += cents
            rows.append(
                {
                    "area": area,
                    "basis": basis,
                    "method": method,
                    "payments": payments,
                    "cents": cents,
                }
            )
    total_cents = sum(bucket["cents"] for bucket in by_method.values())
    methods = [
        {
            "method": method,
            "payments": bucket["payments"],
            "cents": bucket["cents"],
            "share_bps": cc.bps(bucket["cents"], total_cents),
            "average_cents": cc.per_unit(bucket["cents"], bucket["payments"]),
        }
        for method, bucket in sorted(by_method.items(), key=lambda item: -item[1]["cents"])
    ]
    for row in rows:
        row["share_bps"] = cc.bps(cc.num(row, "cents"), total_cents)
    cash_bps = cc.bps(by_method.get("cash", {"cents": 0})["cents"], total_cents)
    return {
        "from_on": start,
        "to_on": end,
        "coverage": [area for area, _, _ in _PAYMENT_SOURCES],
        "methods": methods,
        "rows": rows,
        "totals": {
            "payments": sum(bucket["payments"] for bucket in by_method.values()),
            "cents": total_cents,
            "cash_bps": cash_bps,
        },
        "cash_threshold_bps": threshold,
        "attention": 1 if cash_bps > threshold else 0,
    }


# Daily net by area: each area's own day grouping where it
# has one, direct cohort SQL where it does not (banquet
# groups by month, rentals ride inside school). The net
# definitions match the reconciliation exactly, so a daily
# series over a window sums to the reconciliation net for
# every area except ticketing refunds, which the ticket day
# grouping lands on the refund day rather than the sale day.
_DAILY_ASKS: tuple[
    tuple[str, Callable[[sqlite3.Connection, str | None, str | None], dict[str, object]], str],
    ...,
] = (
    (
        "ticketing",
        lambda conn, a, b: ticket_reports.revenue(conn, by="day", from_on=a, to_on=b),
        "net_cents",
    ),
    (
        "retail",
        lambda conn, a, b: retail_reports.revenue(conn, by="day", from_on=a, to_on=b),
        "net_total_cents",
    ),
    (
        "dining",
        lambda conn, a, b: dining_reports.revenue(conn, by="day", from_on=a, to_on=b),
        "total_cents",
    ),
    (
        "lodge",
        lambda conn, a, b: lodge_reports.revenue(conn, grouping="day", from_on=a, to_on=b),
        "net_cents",
    ),
    (
        "spa",
        lambda conn, a, b: spa_reports.revenue(conn, grouping="day", from_on=a, to_on=b),
        "net_cents",
    ),
    (
        "school",
        lambda conn, a, b: school_reports.revenue(conn, group_by="day", from_on=a, to_on=b),
        "net_cents",
    ),
    (
        "tours",
        lambda conn, a, b: tour_reports.revenue(conn, grouping="day", from_on=a, to_on=b),
        "net_cents",
    ),
    (
        "parking",
        lambda conn, a, b: parking_reports.revenue(conn, by="day", from_on=a, to_on=b),
        "net_cents",
    ),
    (
        "events",
        lambda conn, a, b: event_reports.revenue(conn, by="day", from_on=a, to_on=b),
        "net_cents",
    ),
    (
        "kids",
        lambda conn, a, b: kids_reports.revenue(conn, grouping="day", from_on=a, to_on=b),
        "net_cents",
    ),
)

_DAILY_SQL: tuple[tuple[str, str], ...] = (
    (
        "banquet",
        "SELECT date(starts_at) AS day, COALESCE(SUM(CASE WHEN status = 'cancelled' "
        "THEN cancellation_fee_cents ELSE total_cents END), 0) AS cents "
        "FROM banquet_bookings WHERE (? IS NULL OR date(starts_at) >= ?) "
        "AND (? IS NULL OR date(starts_at) <= ?) GROUP BY day",
    ),
    (
        "rentals",
        "SELECT date(in_at) AS day, COALESCE(SUM(total_cents), 0) AS cents "
        "FROM rentals WHERE status = 'returned' AND in_at IS NOT NULL "
        "AND (? IS NULL OR date(in_at) >= ?) AND (? IS NULL OR date(in_at) <= ?) "
        "GROUP BY day",
    ),
)


def daily_series(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Net cents per day across every area, weekends split out.

    With both window ends stated every day in the window is
    stated, zero days included, up to a 731-day span; without
    them only days with activity appear. Best and worst days,
    the average per stated day, and weekend versus weekday
    net are exact integers over the same rows.
    """
    start, end = cc.window(from_on, to_on)
    per_day: dict[str, dict[str, int]] = {}
    for area, ask, net_field in _DAILY_ASKS:
        payload = ask(conn, start, end)
        found_rows = payload["rows"]
        assert isinstance(found_rows, list)
        for entry in found_rows:
            assert isinstance(entry, dict)
            day = str(entry.get("group") or entry.get("day"))
            per_day.setdefault(day, dict.fromkeys(AREAS, 0))[area] += cc.num(entry, net_field)
    for area, sql in _DAILY_SQL:
        for found in cc.query(conn, sql, (start, start, end, end)):
            day = str(found["day"])
            per_day.setdefault(day, dict.fromkeys(AREAS, 0))[area] += int(found["cents"])
    if start and end:
        first = timeutil.parse_stored_date(start)
        span = (timeutil.parse_stored_date(end) - first).days + 1
        if span > 731:
            raise ValidationError(
                "daily series window must not exceed 731 days", code="window_too_wide"
            )
        for offset in range(span):
            per_day.setdefault(cc.day_text(first + timedelta(days=offset)), dict.fromkeys(AREAS, 0))
    rows: list[dict[str, object]] = []
    weekend_net = 0
    weekday_net = 0
    for day in sorted(per_day):
        areas = per_day[day]
        total = sum(areas.values())
        if timeutil.parse_stored_date(day).weekday() >= 5:
            weekend_net += total
        else:
            weekday_net += total
        rows.append({"date": day, "areas": areas, "net_cents": total})
    total_net = weekend_net + weekday_net
    best = max(rows, key=lambda row: cc.num(row, "net_cents"), default=None)
    worst = min(rows, key=lambda row: cc.num(row, "net_cents"), default=None)
    return {
        "from_on": start,
        "to_on": end,
        "rows": rows,
        "totals": {
            "days": len(rows),
            "net_cents": total_net,
            "average_day_cents": cc.per_unit(total_net, len(rows)),
            "weekend_net_cents": weekend_net,
            "weekday_net_cents": weekday_net,
            "weekend_bps": cc.bps(weekend_net, total_net),
            "best_day": best["date"] if best else None,
            "best_day_cents": cc.num(best, "net_cents") if best else 0,
            "worst_day": worst["date"] if worst else None,
            "worst_day_cents": cc.num(worst, "net_cents") if worst else 0,
        },
        "attention": sum(1 for row in rows if cc.num(row, "net_cents") < 0),
    }
