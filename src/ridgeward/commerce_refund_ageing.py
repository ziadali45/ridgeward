"""Refund ageing across the trading areas, split from commerce_revenue.

The reconciliation in commerce_revenue states each area's revenue;
this module ages the refunds behind those totals by how long ago
they were issued, reading the same per-area refund sources."""

from __future__ import annotations

import sqlite3

from ridgeward import commerce_common as cc
from ridgeward import timeutil
from ridgeward.vocab_commerce import AGE_BUCKETS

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
