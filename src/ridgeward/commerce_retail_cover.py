"""Retail stock cover: weeks of shelf stock per shop.

Cover divides units on hand by the window's selling rate and
states the capacity it divides by, keeping retail's own money
definition so the figure traces to the retail revenue report.
"""

from __future__ import annotations

import sqlite3

from ridgeward import commerce_common as cc
from ridgeward import retail_revenue


def retail_stock_cover(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Weeks of shelf stock at the window's selling rate, per shop.

    Cover divides units on hand by units sold per week in
    the window; a shop that sold nothing states zero cover
    rather than infinity, with its whole stock counted dead.
    Dead stock is active products holding units that sold
    none in the window, valued at cost. Cover beyond a year
    of weeks exits 1: that shelf is a warehouse.
    """
    first, last = cc.required_window(from_on, to_on)
    days = (last - first).days + 1
    revenue = retail_revenue.revenue(
        conn, by="shop", from_on=cc.day_text(first), to_on=cc.day_text(last)
    )
    money_by_shop = {str(row["group"]): row for row in cc.rows_of(revenue)}
    stock = cc.query(
        conn,
        "SELECT s.code AS shop, COUNT(p.id) AS products, "
        "COALESCE(SUM(p.stock_units), 0) AS stock_units, "
        "COALESCE(SUM(p.stock_units * p.cost_cents), 0) AS stock_cost_cents, "
        "COALESCE(SUM(p.stock_units * p.price_cents), 0) AS stock_value_cents, "
        "COALESCE(SUM(p.status = 'active' AND p.stock_units <= p.reorder_point), 0) "
        "AS low_stock_products "
        "FROM retail_shops s LEFT JOIN retail_products p ON p.shop_id = s.id "
        "GROUP BY s.code ORDER BY s.code",
    )
    dead = cc.query(
        conn,
        "SELECT s.code AS shop, COUNT(*) AS dead_products, "
        "COALESCE(SUM(p.stock_units), 0) AS dead_units, "
        "COALESCE(SUM(p.stock_units * p.cost_cents), 0) AS dead_cost_cents "
        "FROM retail_products p JOIN retail_shops s ON s.id = p.shop_id "
        "WHERE p.status = 'active' AND p.stock_units > 0 AND NOT EXISTS ("
        "SELECT 1 FROM retail_sale_lines l JOIN retail_sales v ON v.id = l.sale_id "
        "WHERE l.product_id = p.id AND v.status = 'completed' "
        "AND date(v.completed_at) >= ? AND date(v.completed_at) <= ?) "
        "GROUP BY s.code",
        (cc.day_text(first), cc.day_text(last)),
    )
    dead_by_shop = {str(row["shop"]): row for row in dead}
    rows: list[dict[str, object]] = []
    for shop in stock:
        code = str(shop["shop"])
        money = money_by_shop.get(code, {})
        units_sold = cc.num(money, "units") if money else 0
        stock_units = int(shop["stock_units"])
        buried = dead_by_shop.get(code)
        rows.append(
            {
                "group": code,
                "products": int(shop["products"]),
                "stock_units": stock_units,
                "stock_cost_cents": int(shop["stock_cost_cents"]),
                "stock_value_cents": int(shop["stock_value_cents"]),
                "low_stock_products": int(shop["low_stock_products"]),
                "units_sold": units_sold,
                "net_total_cents": cc.num(money, "net_total_cents") if money else 0,
                "margin_bps": cc.num(money, "margin_bps") if money else 0,
                "return_bps": cc.bps(
                    cc.num(money, "refunds_cents") if money else 0,
                    cc.num(money, "total_cents") if money else 0,
                ),
                "weeks_cover_x10": (
                    cc.average_x10(stock_units * days, units_sold * 7) if units_sold else 0
                ),
                "dead_products": int(buried["dead_products"]) if buried else 0,
                "dead_units": int(buried["dead_units"]) if buried else 0,
                "dead_cost_cents": int(buried["dead_cost_cents"]) if buried else 0,
            }
        )
    totals = cc.row_totals(
        rows,
        (
            "stock_units",
            "stock_cost_cents",
            "units_sold",
            "net_total_cents",
            "dead_cost_cents",
            "low_stock_products",
        ),
    )
    return cc.window_payload(
        rows,
        totals,
        cc.attention_over(rows, "weeks_cover_x10", 520),
        from_on=cc.day_text(first),
        to_on=cc.day_text(last),
        days=days,
    )
