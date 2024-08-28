"""Retail reports: day summary and shrinkage.

Revenue with margin lives in ``retail_revenue``, built on the
completed-lines reader kept here.

Every figure is an exact integer -- cents, units, basis points --
and sale money is recomputed per line before grouping, because
discount and tax round half up per line and an aggregate-first
sum would drift by cents against the receipts customers hold.
Revenue counts completed sales on the day they completed;
returns in the window ride alongside as refunds, never netted
away silently, and margin is discounted revenue less cost.

Problem reports answer negative: a summary with low stock or
overdue purchase orders, and any shrinkage in its window, exit
1 so the desk sees them in the exit code.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil
from ridgeward.retail_common import MONEY_KEYS, line_money, margin_bps
from ridgeward.retail_products import list_products

_SUMMARY_SQL = (
    "WITH d AS (SELECT ? AS day) SELECT "
    "(SELECT COUNT(*) FROM retail_shops) AS shops_total, "
    "(SELECT COUNT(*) FROM retail_shops WHERE status = 'open') AS shops_open, "
    "(SELECT COUNT(*) FROM retail_shops WHERE status = 'seasonal') AS shops_seasonal, "
    "(SELECT COUNT(*) FROM retail_shops WHERE status = 'closed') AS shops_closed, "
    "(SELECT COUNT(*) FROM retail_products WHERE status = 'active') AS products_active, "
    "(SELECT COUNT(*) FROM retail_products WHERE status = 'discontinued') "
    "AS products_discontinued, "
    "(SELECT COUNT(*) FROM retail_products WHERE status = 'active' "
    "AND stock_units <= reorder_point) AS low_stock_products, "
    "(SELECT COALESCE(SUM(reorder_point + 1 - stock_units), 0) FROM retail_products "
    "WHERE status = 'active' AND stock_units <= reorder_point) "
    "AS low_stock_shortfall_units, "
    "(SELECT COALESCE(SUM(stock_units), 0) FROM retail_products) AS stock_units_total, "
    "(SELECT COALESCE(SUM(stock_units * cost_cents), 0) FROM retail_products) "
    "AS stock_cost_cents, "
    "(SELECT COALESCE(SUM(stock_units * price_cents), 0) FROM retail_products) "
    "AS stock_value_cents, "
    "(SELECT COUNT(*) FROM retail_sales WHERE status = 'open') AS sales_open, "
    "(SELECT COUNT(*) FROM retail_sales, d WHERE status = 'completed' "
    "AND date(completed_at) = d.day) AS sales_completed_on_day, "
    "(SELECT COUNT(*) FROM retail_sales, d WHERE status = 'voided' "
    "AND date(completed_at) = d.day) AS sales_voided_on_day, "
    "(SELECT COUNT(*) FROM retail_returns, d WHERE date(returned_at) = d.day) "
    "AS returns_on_day, "
    "(SELECT COALESCE(SUM(refund_cents), 0) FROM retail_returns, d "
    "WHERE date(returned_at) = d.day) AS refunds_cents_on_day, "
    "(SELECT COALESCE(SUM(exchange_cents), 0) FROM retail_returns, d "
    "WHERE date(returned_at) = d.day) AS exchange_cents_on_day, "
    "(SELECT COALESCE(SUM(cost_cents), 0) FROM retail_stock_movements, d "
    "WHERE date(occurred_at) = d.day AND kind IN "
    "('damage', 'shrinkage', 'count_loss', 'damaged_return')) "
    "AS shrinkage_cents_on_day, "
    "(SELECT COUNT(*) FROM retail_purchase_orders WHERE status = 'open') AS orders_open, "
    "(SELECT COUNT(*) FROM retail_purchase_orders WHERE status = 'partial') "
    "AS orders_partial, "
    "(SELECT COUNT(*) FROM retail_purchase_orders, d WHERE status != 'received' "
    "AND expected_on IS NOT NULL AND expected_on < d.day) AS orders_overdue, "
    "(SELECT COALESCE(SUM(l.quantity_ordered - l.quantity_received), 0) "
    "FROM retail_po_lines l JOIN retail_purchase_orders o ON o.id = l.order_id "
    "WHERE o.status != 'received') AS units_outstanding"
)
_SUMMARY_FIELDS_TEXT = (
    "shops_total shops_open shops_seasonal shops_closed products_active "
    "products_discontinued low_stock_products low_stock_shortfall_units "
    "stock_units_total stock_cost_cents stock_value_cents sales_open "
    "sales_completed_on_day sales_voided_on_day returns_on_day "
    "refunds_cents_on_day exchange_cents_on_day shrinkage_cents_on_day "
    "orders_open orders_partial orders_overdue units_outstanding"
)


def _completed_lines(
    conn: records.Connection, start: str | None, end: str | None
) -> list[dict[str, object]]:
    """Completed-sale lines in a window with per-line exact money."""
    rows = conn.execute(
        "SELECT l.*, v.code AS sale_code, v.discount_pct AS discount_pct, "
        "s.code AS shop_code, date(v.completed_at) AS completed_day "
        "FROM retail_sale_lines l JOIN retail_sales v ON v.id = l.sale_id "
        "JOIN retail_shops s ON s.id = v.shop_id WHERE v.status = 'completed' "
        "AND (? IS NULL OR date(v.completed_at) >= ?) "
        "AND (? IS NULL OR date(v.completed_at) <= ?) "
        "ORDER BY v.completed_at, l.id",
        (start, start, end, end),
    ).fetchall()
    lines: list[dict[str, object]] = []
    for row in rows:
        money = line_money(
            int(row["quantity"]),
            int(row["unit_price_cents"]),
            int(row["unit_cost_cents"]),
            int(row["discount_pct"]),
            int(row["tax_bps"]),
        )
        lines.append(
            {
                "sale_code": str(row["sale_code"]),
                "shop_code": str(row["shop_code"]),
                "category": str(row["category"]),
                "completed_day": str(row["completed_day"]),
                "quantity": int(row["quantity"]),
                **money,
            }
        )
    return lines


def summary(conn: records.Connection, *, as_of: str | None = None) -> dict[str, object]:
    day_text = timeutil.format_date(dc.as_of_date(as_of))
    summary_row = conn.execute(_SUMMARY_SQL, (day_text,)).fetchone()
    report: dict[str, object] = {"as_of": day_text}
    report.update({field: int(summary_row[field]) for field in _SUMMARY_FIELDS_TEXT.split()})
    day_lines = _completed_lines(conn, day_text, day_text)
    for key in MONEY_KEYS:
        report[f"{key}_on_day"] = sum(dc.num(line, key) for line in day_lines)
    report["units_sold_on_day"] = sum(dc.num(line, "quantity") for line in day_lines)
    report["margin_bps_on_day"] = margin_bps(
        dc.num(report, "margin_cents_on_day"), dc.num(report, "taxable_cents_on_day")
    )
    report["net_total_cents_on_day"] = dc.num(report, "total_cents_on_day") - dc.num(
        report, "refunds_cents_on_day"
    )
    report["low_stock"] = [
        {
            "code": product["code"],
            "shop_code": product["shop_code"],
            "stock_units": product["stock_units"],
            "reorder_point": product["reorder_point"],
            "shortfall_units": product["shortfall_units"],
        }
        for product in list_products(conn, low_only=True)
    ]
    report["attention"] = dc.num(report, "low_stock_products") + dc.num(report, "orders_overdue")
    return report
