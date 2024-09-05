"""Commerce capacity reports: dining seat yield.

Gate and classroom capacity (tickets, events, kids) lives in
``commerce_capacity_gates``; retail stock cover lives in
``commerce_retail_cover``.

The second yield family: seats, shelf stock, gate scans,
event capacity, and classroom places as denominators. Each
leaf states the capacity it divides by and keeps the owning
area's money definition, so a yield figure can always be
traced to the area report and the register behind it.
"""

from __future__ import annotations

import sqlite3

from ridgeward import commerce_common as cc
from ridgeward import dining_revenue


def dining_yield(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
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
    revenue = dining_revenue.revenue(
        conn, by="venue", from_on=cc.day_text(first), to_on=cc.day_text(last)
    )
    money_by_venue = {str(row["group"]): row for row in cc.rows_of(revenue)}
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
    totals = cc.row_totals(
        rows,
        (
            "seats",
            "seat_days",
            "tabs",
            "covers",
            "total_cents",
            "reservations",
            "no_shows",
        ),
    )
    totals["revenue_per_seat_day_cents"] = cc.per_unit(totals["total_cents"], totals["seat_days"])
    totals["revenue_per_cover_cents"] = cc.per_unit(totals["total_cents"], totals["covers"])
    return cc.window_payload(
        rows,
        totals,
        cc.attention_over(rows, "no_show_bps", 2000),
        from_on=cc.day_text(first),
        to_on=cc.day_text(last),
        days=days,
    )
