"""Commerce day-visit yield: spa, tour, and parking denominators.

Split from ``commerce_yield`` at the stay/event seam: lodge and
banquet yield price nights and venue seats booked ahead, while
these leaves price same-day capacity -- therapist hours, departure
seats, and lot spaces. Basis statements and window rules match the
parent module; money definitions still come from the owning areas.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import commerce_common as cc
from ridgeward import timeutil


def spa_yield(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Therapist utilisation and net per shift hour.

    Shift minutes clip to the window; booked minutes are
    treatment plus turnaround for bookings that still occupy
    the therapist (booked, confirmed, completed, no-show).
    Net is total less refund on those bookings, so a no-show
    fee counts as yield and a cancelled booking counts as
    neither minutes nor money.
    """
    first, last = cc.required_window(from_on, to_on)
    window_start = f"{cc.day_text(first)}T00:00:00"
    window_end = f"{cc.day_text(last + timedelta(days=1))}T00:00:00"
    shifts = cc.query(
        conn,
        "SELECT th.code AS therapist, sh.starts_at, sh.ends_at FROM spa_shifts sh "
        "JOIN spa_therapists th ON th.id = sh.therapist_id "
        "WHERE sh.starts_at < ? AND sh.ends_at > ? ORDER BY th.code, sh.starts_at",
        (window_end, window_start),
    )
    bookings = cc.query(
        conn,
        "SELECT th.code AS therapist, COUNT(*) AS bookings, "
        "COALESCE(SUM(b.party_size), 0) AS guests, "
        "COALESCE(SUM(b.duration_minutes + b.turnaround_minutes), 0) AS booked_minutes, "
        "COALESCE(SUM(b.total_cents - b.refund_cents), 0) AS net_cents "
        "FROM spa_bookings b JOIN spa_therapists th ON th.id = b.therapist_id "
        "WHERE b.status IN ('booked', 'confirmed', 'completed', 'no_show') "
        "AND date(b.starts_at) >= ? AND date(b.starts_at) <= ? GROUP BY th.code",
        (cc.day_text(first), cc.day_text(last)),
    )
    shift_minutes: dict[str, int] = {}
    for shift in shifts:
        starts = max(
            timeutil.parse_stored_datetime(str(shift["starts_at"])),
            timeutil.parse_stored_datetime(window_start),
        )
        ends = min(
            timeutil.parse_stored_datetime(str(shift["ends_at"])),
            timeutil.parse_stored_datetime(window_end),
        )
        minutes = int((ends - starts).total_seconds() // 60)
        code = str(shift["therapist"])
        shift_minutes[code] = shift_minutes.get(code, 0) + max(0, minutes)
    booked_by = {str(row["therapist"]): row for row in bookings}
    rows: list[dict[str, object]] = []
    for code in sorted(set(shift_minutes) | set(booked_by)):
        found = booked_by.get(code)
        minutes_on_shift = shift_minutes.get(code, 0)
        booked_minutes = int(found["booked_minutes"]) if found else 0
        net = int(found["net_cents"]) if found else 0
        rows.append(
            {
                "group": code,
                "shift_minutes": minutes_on_shift,
                "booked_minutes": booked_minutes,
                "bookings": int(found["bookings"]) if found else 0,
                "guests": int(found["guests"]) if found else 0,
                "net_cents": net,
                "utilisation_bps": cc.bps(booked_minutes, minutes_on_shift),
                "net_per_shift_hour_cents": cc.per_unit(net * 60, minutes_on_shift),
                "net_per_booked_hour_cents": cc.per_unit(net * 60, booked_minutes),
            }
        )
    totals = cc.row_totals(
        rows, ("shift_minutes", "booked_minutes", "bookings", "guests", "net_cents")
    )
    totals["utilisation_bps"] = cc.bps(totals["booked_minutes"], totals["shift_minutes"])
    totals["net_per_shift_hour_cents"] = cc.per_unit(
        totals["net_cents"] * 60, totals["shift_minutes"]
    )
    return cc.window_payload(
        rows,
        totals,
        sum(1 for row in rows if cc.num(row, "booked_minutes") > cc.num(row, "shift_minutes")),
        from_on=cc.day_text(first),
        to_on=cc.day_text(last),
    )


def tour_yield(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Departure load and net per capacity seat, per tour product.

    Cancelled departures leave both sides. Live guests are
    booked or checked in; net is total less refund over every
    booking on the surviving departures, so cancellation fees
    yield without occupying a seat. Empty seats price at the
    product's stated per-head price: the revenue the load
    left on the mountain.
    """
    start, end = cc.window(from_on, to_on)
    found = cc.query(
        conn,
        "SELECT p.code AS grp, p.price_cents AS price_cents, "
        "(SELECT COUNT(*) FROM tour_departures d WHERE d.product_id = p.id "
        "AND d.status != 'cancelled' AND (? IS NULL OR date(d.starts_at) >= ?) "
        "AND (? IS NULL OR date(d.starts_at) <= ?)) AS departures, "
        "(SELECT COALESCE(SUM(d.capacity), 0) FROM tour_departures d "
        "WHERE d.product_id = p.id AND d.status != 'cancelled' "
        "AND (? IS NULL OR date(d.starts_at) >= ?) "
        "AND (? IS NULL OR date(d.starts_at) <= ?)) AS capacity_seats, "
        "COALESCE(SUM(CASE WHEN b.status IN ('booked', 'checked_in') "
        "THEN b.party_size ELSE 0 END), 0) AS live_guests, "
        "COALESCE(SUM(CASE WHEN b.id IS NOT NULL "
        "THEN b.total_cents - b.refund_cents ELSE 0 END), 0) AS net_cents, "
        "COUNT(b.id) AS bookings "
        "FROM tour_departures t JOIN tour_products p ON p.id = t.product_id "
        "LEFT JOIN tour_bookings b ON b.departure_id = t.id "
        "WHERE t.status != 'cancelled' "
        "AND (? IS NULL OR date(t.starts_at) >= ?) "
        "AND (? IS NULL OR date(t.starts_at) <= ?) "
        "GROUP BY p.code, p.price_cents ORDER BY grp",
        (start, start, end, end, start, start, end, end, start, start, end, end),
    )
    rows: list[dict[str, object]] = []
    for entry in found:
        capacity = int(entry["capacity_seats"])
        guests = int(entry["live_guests"])
        net = int(entry["net_cents"])
        empty = max(0, capacity - guests)
        rows.append(
            {
                "group": str(entry["grp"]),
                "departures": int(entry["departures"]),
                "capacity_seats": capacity,
                "live_guests": guests,
                "bookings": int(entry["bookings"]),
                "net_cents": net,
                "load_bps": cc.bps(guests, capacity),
                "empty_seats": empty,
                "empty_seat_value_cents": empty * int(entry["price_cents"]),
                "net_per_seat_cents": cc.per_unit(net, capacity),
                "net_per_guest_cents": cc.per_unit(net, guests),
            }
        )
    totals = cc.row_totals(
        rows,
        (
            "departures",
            "capacity_seats",
            "live_guests",
            "bookings",
            "net_cents",
            "empty_seats",
            "empty_seat_value_cents",
        ),
    )
    totals["load_bps"] = cc.bps(totals["live_guests"], totals["capacity_seats"])
    totals["net_per_seat_cents"] = cc.per_unit(totals["net_cents"], totals["capacity_seats"])
    return cc.window_payload(
        rows,
        totals,
        sum(1 for row in rows if cc.num(row, "live_guests") > cc.num(row, "capacity_seats")),
        from_on=start,
        to_on=end,
    )


def parking_yield(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Net parking cents per space-day, per lot.

    Net is the parking area's own by-lot revenue (permits,
    exit charges, overstay, lost tickets, tow fees, refunds
    netted; all-lots permits stay under ``ALL`` with no space
    denominator). Space-days are lot capacity times window
    days, so a big empty lot cannot hide behind a busy small
    one. Overstay share states how much net came from stays
    that outran the maximum.
    """
    from ridgeward import parking_reports

    first, last = cc.required_window(from_on, to_on)
    days = (last - first).days + 1
    revenue = parking_reports.revenue(
        conn, by="lot", from_on=cc.day_text(first), to_on=cc.day_text(last)
    )
    money_by_lot = {str(row["group"]): row for row in cc.rows_of(revenue)}
    lots = cc.query(
        conn, "SELECT code, capacity, ev_spaces, accessible_spaces FROM parking_lots ORDER BY code"
    )
    stays = cc.query(
        conn,
        "SELECT l.code AS lot, COUNT(*) AS exits, "
        "COALESCE(SUM(e.duration_minutes), 0) AS stay_minutes, "
        "COALESCE(SUM(e.overstay_minutes > 0), 0) AS overstays "
        "FROM parking_entries e JOIN parking_lots l ON l.id = e.lot_id "
        "WHERE e.status = 'exited' AND date(e.exited_at) >= ? AND date(e.exited_at) <= ? "
        "GROUP BY l.code",
        (cc.day_text(first), cc.day_text(last)),
    )
    stays_by_lot = {str(row["lot"]): row for row in stays}
    rows: list[dict[str, object]] = []
    for lot in lots:
        code = str(lot["code"])
        capacity = int(lot["capacity"])
        money = money_by_lot.get(code, {})
        stay = stays_by_lot.get(code)
        net = cc.num(money, "net_cents") if money else 0
        exits = int(stay["exits"]) if stay else 0
        rows.append(
            {
                "group": code,
                "capacity": capacity,
                "ev_spaces": int(lot["ev_spaces"]),
                "accessible_spaces": int(lot["accessible_spaces"]),
                "space_days": capacity * days,
                "exits": exits,
                "overstays": int(stay["overstays"]) if stay else 0,
                "average_stay_minutes_x10": cc.average_x10(
                    int(stay["stay_minutes"]) if stay else 0, exits
                ),
                "permit_cents": cc.num(money, "permit_cents") if money else 0,
                "overstay_cents": cc.num(money, "overstay_cents") if money else 0,
                "net_cents": net,
                "net_per_space_day_cents": cc.per_unit(net, capacity * days),
                "overstay_bps": cc.bps(cc.num(money, "overstay_cents") if money else 0, net),
                "exits_per_space_day_x100": cc.per_unit(exits * 100, capacity * days),
            }
        )
    if "ALL" in money_by_lot:
        money = money_by_lot["ALL"]
        rows.append(
            {
                "group": "ALL",
                "capacity": 0,
                "ev_spaces": 0,
                "accessible_spaces": 0,
                "space_days": 0,
                "exits": 0,
                "overstays": 0,
                "average_stay_minutes_x10": 0,
                "permit_cents": cc.num(money, "permit_cents"),
                "overstay_cents": 0,
                "net_cents": cc.num(money, "net_cents"),
                "net_per_space_day_cents": 0,
                "overstay_bps": 0,
                "exits_per_space_day_x100": 0,
            }
        )
    totals = cc.row_totals(rows, ("capacity", "space_days", "exits", "overstays", "net_cents"))
    totals["net_per_space_day_cents"] = cc.per_unit(totals["net_cents"], totals["space_days"])
    return cc.window_payload(
        rows,
        totals,
        sum(1 for row in rows if cc.num(row, "net_cents") < 0),
        from_on=cc.day_text(first),
        to_on=cc.day_text(last),
        days=days,
    )
