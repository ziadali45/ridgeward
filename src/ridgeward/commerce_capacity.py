"""Commerce capacity reports: dining, retail, tickets, events, kids.

The second yield family: seats, shelf stock, gate scans,
event capacity, and classroom places as denominators. Each
leaf states the capacity it divides by and keeps the owning
area's money definition, so a yield figure can always be
traced to the area report and the register behind it.
"""

from __future__ import annotations

import sqlite3

from ridgeward import commerce_common as cc
from ridgeward import dining_reports


def dining_yield(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Revenue per seat-day and per cover, per dining venue.

    Paid-tab money comes from the dining revenue report on
    its closing-day basis; seat-days are venue seats times
    window days. Comp and waste basis points divide by tab
    subtotal and total respectively, and the reservation
    no-show rate rides beside the money it displaced.
    """
    first, last = cc.required_window(from_on, to_on)
    days = (last - first).days + 1
    revenue = dining_reports.revenue(
        conn, by="venue", from_on=cc.day_text(first), to_on=cc.day_text(last)
    )
    money_by_venue = {
        str(row["group"]): row
        for row in revenue["rows"]  # type: ignore[union-attr]
        if isinstance(row, dict)
    }
    venues = cc.query(conn, "SELECT code, seats, status FROM dining_venues ORDER BY code")
    reservations = cc.query(
        conn,
        "SELECT v.code AS venue, COUNT(*) AS reservations, "
        "COALESCE(SUM(r.status = 'no_show'), 0) AS no_shows, "
        "COALESCE(SUM(r.status = 'cancelled'), 0) AS cancellations "
        "FROM dining_reservations r JOIN dining_venues v ON v.id = r.venue_id "
        "WHERE date(r.starts_at) >= ? AND date(r.starts_at) <= ? GROUP BY v.code",
        (cc.day_text(first), cc.day_text(last)),
    )
    bookings_by_venue = {str(row["venue"]): row for row in reservations}
    rows: list[dict[str, object]] = []
    for venue in venues:
        code = str(venue["code"])
        seats = int(venue["seats"])
        money = money_by_venue.get(code, {})
        booking = bookings_by_venue.get(code)
        total = cc.num(money, "total_cents") if money else 0
        covers = cc.num(money, "covers") if money else 0
        booked = int(booking["reservations"]) if booking else 0
        no_shows = int(booking["no_shows"]) if booking else 0
        rows.append(
            {
                "group": code,
                "seats": seats,
                "seat_days": seats * days,
                "tabs": cc.num(money, "tabs") if money else 0,
                "covers": covers,
                "total_cents": total,
                "revenue_per_seat_day_cents": cc.per_unit(total, seats * days),
                "revenue_per_cover_cents": cc.per_unit(total, covers),
                "covers_per_seat_day_x100": cc.per_unit(covers * 100, seats * days),
                "comp_bps": cc.bps(
                    cc.num(money, "comp_cents") if money else 0,
                    cc.num(money, "subtotal_cents") if money else 0,
                ),
                "waste_bps": cc.bps(cc.num(money, "waste_cents") if money else 0, total),
                "tip_bps": cc.bps(cc.num(money, "tip_cents") if money else 0, total),
                "reservations": booked,
                "no_shows": no_shows,
                "no_show_bps": cc.bps(no_shows, booked),
            }
        )
    totals = {
        field: sum(cc.num(row, field) for row in rows)
        for field in ("seats", "seat_days", "tabs", "covers", "total_cents",
                      "reservations", "no_shows")
    }
    totals["revenue_per_seat_day_cents"] = cc.per_unit(
        totals["total_cents"], totals["seat_days"]
    )
    totals["revenue_per_cover_cents"] = cc.per_unit(totals["total_cents"], totals["covers"])
    return {
        "from_on": cc.day_text(first),
        "to_on": cc.day_text(last),
        "days": days,
        "rows": rows,
        "totals": totals,
        "attention": sum(1 for row in rows if cc.num(row, "no_show_bps") > 2000),
    }


def retail_stock_cover(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Weeks of shelf stock at the window's selling rate, per shop.

    Cover divides units on hand by units sold per week in
    the window; a shop that sold nothing states zero cover
    rather than infinity, with its whole stock counted dead.
    Dead stock is active products holding units that sold
    none in the window, valued at cost. Cover beyond a year
    of weeks exits 1: that shelf is a warehouse.
    """
    from ridgeward import retail_reports

    first, last = cc.required_window(from_on, to_on)
    days = (last - first).days + 1
    revenue = retail_reports.revenue(
        conn, by="shop", from_on=cc.day_text(first), to_on=cc.day_text(last)
    )
    money_by_shop = {
        str(row["group"]): row
        for row in revenue["rows"]  # type: ignore[union-attr]
        if isinstance(row, dict)
    }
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
    totals = {
        field: sum(cc.num(row, field) for row in rows)
        for field in ("stock_units", "stock_cost_cents", "units_sold",
                      "net_total_cents", "dead_cost_cents", "low_stock_products")
    }
    return {
        "from_on": cc.day_text(first),
        "to_on": cc.day_text(last),
        "days": days,
        "rows": rows,
        "totals": totals,
        "attention": sum(
            1 for row in rows if cc.num(row, "weeks_cover_x10") > 520
        ),
    }


def ticket_yield(
    conn: sqlite3.Connection,
    *,
    by: str = "channel",
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Net ticket yield per sale, by channel or product.

    Discount divides by list price, commission and refunds by
    paid cents, all on the sold-on cohort the ticket revenue
    report uses. Gate scans in the window ride in the totals:
    acceptance rate and duplicate share state whether the
    yield was actually admitted to the mountain.
    """
    from ridgeward import ticket_reports, validation

    grouping = validation.require_choice(by, "by", ("channel", "product"))
    start, end = cc.window(from_on, to_on)
    revenue = ticket_reports.revenue(conn, by=grouping, from_on=start, to_on=end)
    rows: list[dict[str, object]] = []
    for entry in revenue["rows"]:  # type: ignore[union-attr]
        assert isinstance(entry, dict)
        rows.append(
            {
                "group": entry["group"],
                "sales": cc.num(entry, "sales"),
                "list_price_cents": cc.num(entry, "list_price_cents"),
                "discount_cents": cc.num(entry, "discount_cents"),
                "discount_bps": cc.bps(
                    cc.num(entry, "discount_cents"), cc.num(entry, "list_price_cents")
                ),
                "paid_cents": cc.num(entry, "paid_cents"),
                "commission_cents": cc.num(entry, "commission_cents"),
                "commission_bps": cc.bps(
                    cc.num(entry, "commission_cents"), cc.num(entry, "paid_cents")
                ),
                "refund_cents": cc.num(entry, "refund_cents"),
                "refund_bps": cc.bps(
                    cc.num(entry, "refund_cents"), cc.num(entry, "paid_cents")
                ),
                "net_cents": cc.num(entry, "net_cents"),
                "net_per_sale_cents": cc.per_unit(
                    cc.num(entry, "net_cents"), cc.num(entry, "sales")
                ),
                "yield_bps": cc.bps(
                    cc.num(entry, "net_cents"), cc.num(entry, "list_price_cents")
                ),
            }
        )
    scans = cc.query(
        conn,
        "SELECT COUNT(*) AS scans, COALESCE(SUM(result = 'accepted'), 0) AS accepted, "
        "COALESCE(SUM(result = 'refused'), 0) AS refused, "
        "COALESCE(SUM(duplicate), 0) AS duplicates, "
        "COALESCE(SUM(points_deducted), 0) AS points_deducted FROM ticket_scans "
        "WHERE (? IS NULL OR date(scanned_at) >= ?) AND (? IS NULL OR date(scanned_at) <= ?)",
        (start, start, end, end),
    )[0]
    scan_total = int(scans["scans"])
    totals = {
        field: sum(cc.num(row, field) for row in rows)
        for field in ("sales", "list_price_cents", "paid_cents", "net_cents")
    }
    totals["yield_bps"] = cc.bps(totals["net_cents"], totals["list_price_cents"])
    totals["scans"] = scan_total
    totals["accepted"] = int(scans["accepted"])
    totals["refused"] = int(scans["refused"])
    totals["duplicates"] = int(scans["duplicates"])
    totals["points_deducted"] = int(scans["points_deducted"])
    totals["acceptance_bps"] = cc.bps(int(scans["accepted"]), scan_total)
    totals["net_per_scan_cents"] = cc.per_unit(totals["net_cents"], int(scans["accepted"]))
    return {
        "by": grouping,
        "from_on": start,
        "to_on": end,
        "rows": rows,
        "totals": totals,
        "attention": int(scans["refused"]),
    }
