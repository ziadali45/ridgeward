"""Retail shrinkage report: stock lost, by shop and kind.

Split from retail_reports, which keeps the day summary and
revenue with margin. Shrinkage states units and cents lost
to each recorded kind over the window, per shop, from the
stock movements themselves rather than from sales money.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil
from ridgeward.retail_shops import get_shop
from ridgeward.vocab_retail import SHRINKAGE_KINDS


def shrinkage_report(
    conn: records.Connection,
    *,
    shop_code: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Damage, shrinkage, count losses, and damaged returns by shop.

    Units removed counts what left the shelf; a damaged return
    never reached it, so its units are counted from the return
    record itself and shown as ``damaged_units`` alongside.
    """
    shop_pk = records.record_id(get_shop(conn, shop_code)) if shop_code else None
    start_day, end_day = dc.date_range(from_on, to_on)
    start = timeutil.format_date(start_day) if start_day else None
    end = timeutil.format_date(end_day) if end_day else None
    kinds = ", ".join(f"'{kind}'" for kind in SHRINKAGE_KINDS)
    rows = conn.execute(
        "SELECT s.code AS shop_code, mv.kind AS kind, COUNT(*) AS events, "
        "SUM(-mv.delta_units) AS units_removed, SUM(mv.cost_cents) AS cost_cents "
        "FROM retail_stock_movements mv "
        "JOIN retail_products p ON p.id = mv.product_id "
        "JOIN retail_shops s ON s.id = p.shop_id "
        f"WHERE mv.kind IN ({kinds}) "
        "AND (? IS NULL OR p.shop_id = ?) "
        "AND (? IS NULL OR date(mv.occurred_at) >= ?) "
        "AND (? IS NULL OR date(mv.occurred_at) <= ?) "
        "GROUP BY s.code, mv.kind ORDER BY s.code, mv.kind",
        (shop_pk, shop_pk, start, start, end, end),
    ).fetchall()
    report_rows = [
        {
            "shop_code": str(row["shop_code"]),
            "kind": str(row["kind"]),
            "events": int(row["events"]),
            "units_removed": int(row["units_removed"]),
            "cost_cents": int(row["cost_cents"]),
        }
        for row in rows
    ]
    damaged = conn.execute(
        "SELECT COALESCE(SUM(r.quantity), 0) AS units FROM retail_returns r "
        "JOIN retail_sales v ON v.id = r.sale_id "
        "WHERE r.condition = 'damaged' AND (? IS NULL OR v.shop_id = ?) "
        "AND (? IS NULL OR date(r.returned_at) >= ?) "
        "AND (? IS NULL OR date(r.returned_at) <= ?)",
        (shop_pk, shop_pk, start, start, end, end),
    ).fetchone()
    by_kind = dict.fromkeys(SHRINKAGE_KINDS, 0)
    for report_row in report_rows:
        by_kind[str(report_row["kind"])] += dc.num(report_row, "cost_cents")
    events_total = sum(dc.num(row, "events") for row in report_rows)
    return {
        "shop_code": shop_code.upper() if shop_code else None,
        "from_on": start,
        "to_on": end,
        "rows": report_rows,
        "events_total": events_total,
        "units_removed_total": sum(dc.num(row, "units_removed") for row in report_rows),
        "damaged_units": int(damaged["units"]),
        "shrinkage_cents_total": sum(dc.num(row, "cost_cents") for row in report_rows),
        "shrinkage_cents_by_kind": by_kind,
        "attention": events_total,
    }
