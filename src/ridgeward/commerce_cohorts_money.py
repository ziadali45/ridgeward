"""Commerce money cohorts: payment mix and the daily series.

Split from ``commerce_cohorts`` at the obligation seam:
cancellation states what was given back, while these leaves state
money by payment day and calendar day. Definitions still come from
the owning areas; nothing here re-prices a booking.
"""

from __future__ import annotations

import sqlite3

from ridgeward import commerce_common as cc
from ridgeward import validation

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
