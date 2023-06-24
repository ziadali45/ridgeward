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


def event_fill(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Capacity fill and fee collection per event.

    Confirmed entries are entered plus checked in; fill
    divides them by stated capacity. Collection is fees paid
    over fees due across every entry, refunds stated beside
    net so a withdrawn field cannot look collected. A
    waitlist beside unfilled capacity, or fill past capacity,
    is the attention count.
    """
    start, end = cc.window(from_on, to_on)
    found = cc.query(
        conn,
        "SELECT e.code AS grp, e.kind, e.capacity, e.status, "
        "COALESCE(en.entries, 0) AS entries, COALESCE(en.confirmed, 0) AS confirmed, "
        "COALESCE(en.checked_in, 0) AS checked_in, "
        "COALESCE(en.waitlisted, 0) AS waitlisted, "
        "COALESCE(en.withdrawn, 0) AS withdrawn, "
        "COALESCE(en.fee_due_cents, 0) AS fee_due_cents, "
        "COALESCE(en.fee_paid_cents, 0) AS fee_paid_cents, "
        "COALESCE(en.fee_refunded_cents, 0) AS fee_refunded_cents "
        "FROM events e LEFT JOIN ("
        "SELECT event_id, COUNT(*) AS entries, "
        "SUM(status IN ('entered', 'checked_in')) AS confirmed, "
        "SUM(status = 'checked_in') AS checked_in, "
        "SUM(status = 'waitlisted') AS waitlisted, "
        "SUM(status IN ('withdrawn', 'refunded')) AS withdrawn, "
        "SUM(fee_due_cents) AS fee_due_cents, SUM(fee_paid_cents) AS fee_paid_cents, "
        "SUM(fee_refunded_cents) AS fee_refunded_cents "
        "FROM event_entries GROUP BY event_id) en ON en.event_id = e.id "
        "WHERE (? IS NULL OR date(e.starts_at) >= ?) "
        "AND (? IS NULL OR date(e.starts_at) <= ?) ORDER BY e.starts_at, e.code",
        (start, start, end, end),
    )
    rows: list[dict[str, object]] = []
    for entry in found:
        capacity = int(entry["capacity"])
        confirmed = int(entry["confirmed"])
        paid = int(entry["fee_paid_cents"])
        refunded = int(entry["fee_refunded_cents"])
        rows.append(
            {
                "group": str(entry["grp"]),
                "kind": str(entry["kind"]),
                "status": str(entry["status"]),
                "capacity": capacity,
                "entries": int(entry["entries"]),
                "confirmed": confirmed,
                "checked_in": int(entry["checked_in"]),
                "waitlisted": int(entry["waitlisted"]),
                "withdrawn": int(entry["withdrawn"]),
                "fill_bps": cc.bps(confirmed, capacity),
                "seats_left": capacity - confirmed,
                "fee_due_cents": int(entry["fee_due_cents"]),
                "fee_paid_cents": paid,
                "fee_refunded_cents": refunded,
                "net_cents": paid - refunded,
                "collection_bps": cc.bps(paid, int(entry["fee_due_cents"])),
                "checkin_bps": cc.bps(int(entry["checked_in"]), confirmed),
                "net_per_capacity_cents": cc.per_unit(paid - refunded, capacity),
            }
        )
    totals = {
        field: sum(cc.num(row, field) for row in rows)
        for field in ("capacity", "entries", "confirmed", "checked_in", "waitlisted",
                      "fee_due_cents", "fee_paid_cents", "fee_refunded_cents", "net_cents")
    }
    totals["fill_bps"] = cc.bps(totals["confirmed"], totals["capacity"])
    totals["collection_bps"] = cc.bps(totals["fee_paid_cents"], totals["fee_due_cents"])
    return {
        "from_on": start,
        "to_on": end,
        "rows": rows,
        "totals": totals,
        "attention": sum(
            1
            for row in rows
            if cc.num(row, "confirmed") > cc.num(row, "capacity")
            or (cc.num(row, "waitlisted") > 0 and cc.num(row, "seats_left") > 0)
        ),
    }


def kids_yield(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Enrolment fill against room-day capacity, per programme.

    Capacity counts each room once per session date the
    programme actually ran in it, so two programmes sharing a
    room on one day each state the room they used. Net is
    total less refund plus late fees, matching kids revenue;
    sibling discount divides by stated price.
    """
    start, end = cc.window(from_on, to_on)
    enrolments = cc.query(
        conn,
        "SELECT p.code AS programme, e.session_date, r.code AS room, r.capacity, "
        "e.status, e.price_cents, e.discount_cents, e.total_cents, e.refund_cents, "
        "COALESCE(a.late_fee_cents, 0) AS late_fee_cents "
        "FROM kids_enrolments e JOIN kids_programmes p ON p.id = e.programme_id "
        "JOIN kids_rooms r ON r.id = e.room_id "
        "LEFT JOIN kids_attendance a ON a.enrolment_id = e.id "
        "WHERE (? IS NULL OR e.session_date >= ?) AND (? IS NULL OR e.session_date <= ?) "
        "ORDER BY p.code, e.session_date, e.id",
        (start, start, end, end),
    )
    groups: dict[str, dict[str, object]] = {}
    for entry in enrolments:
        code = str(entry["programme"])
        group = groups.setdefault(
            code,
            {
                "enrolments": 0, "live": 0, "cancelled": 0, "price_cents": 0,
                "discount_cents": 0, "net_cents": 0, "late_fee_cents": 0,
                "room_days": {},
            },
        )
        group["enrolments"] = int(group["enrolments"]) + 1  # type: ignore[arg-type]
        live = entry["status"] == "enrolled"
        group["live"] = int(group["live"]) + (1 if live else 0)  # type: ignore[arg-type]
        group["cancelled"] = int(group["cancelled"]) + (0 if live else 1)  # type: ignore[arg-type]
        for field in ("price_cents", "discount_cents", "late_fee_cents"):
            group[field] = int(group[field]) + int(entry[field])  # type: ignore[arg-type]
        group["net_cents"] = int(group["net_cents"]) + (  # type: ignore[arg-type]
            int(entry["total_cents"]) - int(entry["refund_cents"])
            + int(entry["late_fee_cents"])
        )
        room_days = group["room_days"]
        assert isinstance(room_days, dict)
        room_days[(str(entry["room"]), str(entry["session_date"]))] = int(entry["capacity"])
    rows: list[dict[str, object]] = []
    for code in sorted(groups):
        group = groups[code]
        room_days = group.pop("room_days")
        assert isinstance(room_days, dict)
        capacity = sum(room_days.values())
        figures = {field: int(group[field]) for field in group}  # type: ignore[arg-type]
        rows.append(
            {
                "group": code,
                **figures,
                "room_days": len(room_days),
                "capacity_places": capacity,
                "fill_bps": cc.bps(figures["live"], capacity),
                "discount_bps": cc.bps(figures["discount_cents"], figures["price_cents"]),
                "net_per_place_cents": cc.per_unit(figures["net_cents"], capacity),
                "net_per_enrolment_cents": cc.per_unit(
                    figures["net_cents"], figures["enrolments"]
                ),
            }
        )
    totals = {
        field: sum(cc.num(row, field) for row in rows)
        for field in ("enrolments", "live", "cancelled", "capacity_places", "net_cents")
    }
    totals["fill_bps"] = cc.bps(totals["live"], totals["capacity_places"])
    return {
        "from_on": start,
        "to_on": end,
        "rows": rows,
        "totals": totals,
        "attention": sum(
            1 for row in rows if cc.num(row, "live") > cc.num(row, "capacity_places")
        ),
    }
