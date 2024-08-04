"""Paid-tab dining revenue by venue or closing day.

Split from ``dining_reports``, which keeps the day summary.
Revenue buckets recompute per-tab exact money and carry
waste cents for the same window beside the takings, so a
venue's revenue and its spoilage argue side by side.
"""

from __future__ import annotations

from ridgeward import records
from ridgeward.dining_reports import _MONEY_FIELDS, _paid_tab_money
from ridgeward.dining_reports_common import dc, validation
from ridgeward.vocab_dining import REVENUE_GROUPINGS


def _blank_bucket() -> dict[str, int]:
    return {"tabs": 0, "covers": 0, "waste_cents": 0, **dict.fromkeys(_MONEY_FIELDS, 0)}

def revenue(
    conn: records.Connection, *, by: str = "venue", from_on: str | None = None,
    to_on: str | None = None
) -> dict[str, object]:
    """Paid-tab revenue and covers by venue or by closing day.

    Waste cents for the same window ride along per group, so a
    venue's takings and its spoilage argue side by side.
    """
    grouping = validation.require_choice(by, "by", REVENUE_GROUPINGS)
    start, end = dc.window_bounds(from_on, to_on)
    buckets: dict[str, dict[str, int]] = {}
    for tab in _paid_tab_money(conn, start, end):
        key = str(tab["venue_code"] if grouping == "venue" else tab["closed_day"])
        bucket = buckets.setdefault(key, _blank_bucket())
        bucket["tabs"] += 1
        bucket["covers"] += dc.num(tab, "covers")
        for field in _MONEY_FIELDS:
            bucket[field] += dc.num(tab, field)
    waste_key = "v.code" if grouping == "venue" else "date(mv.occurred_at)"
    waste_rows = conn.execute(
        f"SELECT {waste_key} AS grp, SUM(mv.cost_cents) AS waste_cents "
        "FROM dining_stock_movements mv "
        "JOIN dining_ingredients g ON g.id = mv.ingredient_id "
        "JOIN dining_venues v ON v.id = g.venue_id "
        "WHERE mv.kind IN ('waste', 'spoilage', 'breakage', 'expired') "
        "AND (? IS NULL OR date(mv.occurred_at) >= ?) "
        "AND (? IS NULL OR date(mv.occurred_at) <= ?) "
        f"GROUP BY {waste_key}",
        (start, start, end, end),
    ).fetchall()
    for waste_row in waste_rows:
        bucket = buckets.setdefault(str(waste_row["grp"]), _blank_bucket())
        bucket["waste_cents"] += int(waste_row["waste_cents"])
    rows: list[dict[str, object]] = []
    for key in sorted(buckets):
        bucket = buckets[key]
        rows.append(
            {
                "group": key,
                **bucket,
                "revenue_per_cover_cents": (
                    dc.ratio_round(bucket["total_cents"], bucket["covers"])
                    if bucket["covers"]
                    else 0
                ),
            }
        )
    totals = records.row_totals(rows, tuple(_blank_bucket()))
    return {
        "by": grouping,
        "from_on": start,
        "to_on": end,
        "rows": rows,
        "totals": {
            **totals,
            "revenue_per_cover_cents": (
                dc.ratio_round(totals["total_cents"], totals["covers"]) if totals["covers"] else 0
            ),
        },
    }
