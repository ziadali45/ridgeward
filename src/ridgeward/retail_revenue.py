"""Retail revenue report: grouped margin with returns alongside.

Split from ``retail_reports``, which keeps the day summary.
Every figure is an exact integer -- cents, units, basis
points -- and sale money is recomputed per line before
grouping, because discount and tax round half up per line.
Revenue counts completed sales on the day they completed;
returns in the window ride alongside as refunds, never netted
away silently, and margin is discounted revenue less cost.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, validation
from ridgeward.retail_common import MONEY_KEYS, margin_bps
from ridgeward.retail_reports import _completed_lines
from ridgeward.vocab_retail import REVENUE_GROUPINGS


def _blank_bucket() -> dict[str, object]:
    return {
        "sales": 0,
        "units": 0,
        "refunds_cents": 0,
        "exchange_cents": 0,
        **dict.fromkeys(MONEY_KEYS, 0),
    }


def revenue(
    conn: records.Connection, *, by: str = "shop", from_on: str | None = None,
    to_on: str | None = None
) -> dict[str, object]:
    """Completed-sale revenue and margin by shop, category, or day.

    Refunds and exchange charges from returns in the same window
    group the same way, so a shop's takings and its give-backs
    argue side by side and the net is exact.
    """
    grouping = validation.require_choice(by, "by", REVENUE_GROUPINGS)
    start, end = dc.window_bounds(from_on, to_on)
    key_of = {"shop": "shop_code", "category": "category", "day": "completed_day"}[grouping]
    buckets: dict[str, dict[str, object]] = {}
    seen_sales: dict[str, set[str]] = {}
    for line in _completed_lines(conn, start, end):
        key = str(line[key_of])
        bucket = buckets.setdefault(key, _blank_bucket())
        seen_sales.setdefault(key, set()).add(str(line["sale_code"]))
        bucket["units"] = dc.num(bucket, "units") + dc.num(line, "quantity")
        for money_key in MONEY_KEYS:
            bucket[money_key] = dc.num(bucket, money_key) + dc.num(line, money_key)
    return_key = {"shop": "s.code", "category": "p.category", "day": "date(r.returned_at)"}[
        grouping
    ]
    return_rows = conn.execute(
        f"SELECT {return_key} AS grp, SUM(r.refund_cents) AS refunds_cents, "
        "SUM(r.exchange_cents) AS exchange_cents FROM retail_returns r "
        "JOIN retail_sales v ON v.id = r.sale_id "
        "JOIN retail_shops s ON s.id = v.shop_id "
        "JOIN retail_products p ON p.id = r.product_id "
        "WHERE (? IS NULL OR date(r.returned_at) >= ?) "
        "AND (? IS NULL OR date(r.returned_at) <= ?) "
        f"GROUP BY {return_key}",
        (start, start, end, end),
    ).fetchall()
    for return_row in return_rows:
        bucket = buckets.setdefault(str(return_row["grp"]), _blank_bucket())
        bucket["refunds_cents"] = int(return_row["refunds_cents"])
        bucket["exchange_cents"] = int(return_row["exchange_cents"])
    rows: list[dict[str, object]] = []
    for key in sorted(buckets):
        bucket = buckets[key]
        bucket["sales"] = len(seen_sales.get(key, set()))
        bucket["margin_bps"] = margin_bps(
            dc.num(bucket, "margin_cents"), dc.num(bucket, "taxable_cents")
        )
        bucket["net_total_cents"] = dc.num(bucket, "total_cents") - dc.num(bucket, "refunds_cents")
        rows.append({"group": key, **bucket})
    totals = _blank_bucket()
    for bucket in buckets.values():
        for field in totals:
            totals[field] = dc.num(totals, field) + dc.num(bucket, field)
    totals["margin_bps"] = margin_bps(
        dc.num(totals, "margin_cents"), dc.num(totals, "taxable_cents")
    )
    totals["net_total_cents"] = dc.num(totals, "total_cents") - dc.num(totals, "refunds_cents")
    return {"by": grouping, "from_on": start, "to_on": end, "rows": rows, "totals": totals}
