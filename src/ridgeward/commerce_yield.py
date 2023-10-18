"""Commerce yield reports: revenue against the capacity that made it.

Occupancy alone flatters a cheap full house and ADR alone
flatters an empty expensive one, so every yield leaf states
the capacity denominator beside the money: available
room-nights, departure seats, therapist hours, lot spaces,
venue seats. Windows are required at both ends wherever a
denominator divides by days, and stays are clipped to the
window so a long booking cannot inflate a short report.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import commerce_common as cc
from ridgeward import dining_common as dc
from ridgeward import timeutil


def lodge_yield(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Occupancy, ADR, and RevPAR per lodge property.

    Available room-nights are non-retired rooms times window
    days. Sold nights clip each live reservation (held,
    confirmed, checked in or out) to the window, and room
    revenue prorates the stated room total over the clipped
    nights, half up per reservation, so ADR is revenue per
    sold night and RevPAR revenue per available night.
    """
    first, last = cc.required_window(from_on, to_on)
    days = (last - first).days + 1
    properties = cc.query(
        conn,
        "SELECT p.code AS property, COUNT(r.id) AS rooms FROM lodge_properties p "
        "LEFT JOIN lodge_rooms r ON r.property_id = p.id AND r.status != 'retired' "
        "GROUP BY p.id ORDER BY p.code",
    )
    stays = cc.query(
        conn,
        "SELECT p.code AS property, v.check_in_on, v.check_out_on, v.nights, "
        "v.room_total_cents, v.party_size FROM lodge_reservations v "
        "JOIN lodge_properties p ON p.id = v.property_id "
        "WHERE v.status IN ('held', 'confirmed', 'checked_in', 'checked_out') "
        "AND v.check_in_on <= ? AND v.check_out_on > ?",
        (cc.day_text(last), cc.day_text(first)),
    )
    sold: dict[str, dict[str, int]] = {}
    for stay in stays:
        check_in = timeutil.parse_stored_date(str(stay["check_in_on"]))
        check_out = timeutil.parse_stored_date(str(stay["check_out_on"]))
        clipped = (min(check_out, last + timedelta(days=1)) - max(check_in, first)).days
        if clipped <= 0:
            continue
        bucket = sold.setdefault(
            str(stay["property"]),
            {"reservations": 0, "sold_nights": 0, "guest_nights": 0, "room_cents": 0},
        )
        bucket["reservations"] += 1
        bucket["sold_nights"] += clipped
        bucket["guest_nights"] += clipped * int(stay["party_size"])
        bucket["room_cents"] += _prorate(
            int(stay["room_total_cents"]), clipped, int(stay["nights"])
        )
    rows: list[dict[str, object]] = []
    for prop in properties:
        code = str(prop["property"])
        rooms = int(prop["rooms"])
        available = rooms * days
        bucket = sold.get(
            code, {"reservations": 0, "sold_nights": 0, "guest_nights": 0, "room_cents": 0}
        )
        rows.append(
            {
                "group": code,
                "rooms": rooms,
                "available_nights": available,
                **bucket,
                "occupancy_bps": cc.bps(bucket["sold_nights"], available),
                "adr_cents": cc.per_unit(bucket["room_cents"], bucket["sold_nights"]),
                "revpar_cents": cc.per_unit(bucket["room_cents"], available),
                "per_guest_night_cents": cc.per_unit(bucket["room_cents"], bucket["guest_nights"]),
            }
        )
    totals = {
        field: sum(cc.num(row, field) for row in rows)
        for field in (
            "rooms",
            "available_nights",
            "reservations",
            "sold_nights",
            "guest_nights",
            "room_cents",
        )
    }
    totals["occupancy_bps"] = cc.bps(totals["sold_nights"], totals["available_nights"])
    totals["adr_cents"] = cc.per_unit(totals["room_cents"], totals["sold_nights"])
    totals["revpar_cents"] = cc.per_unit(totals["room_cents"], totals["available_nights"])
    return cc.window_payload(
        rows,
        totals,
        sum(1 for row in rows if cc.num(row, "sold_nights") > cc.num(row, "available_nights")),
        from_on=cc.day_text(first),
        to_on=cc.day_text(last),
        days=days,
    )


def _prorate(total_cents: int, clipped_nights: int, booked_nights: int) -> int:
    """A stay's room total over its clipped nights, half up.

    19,998 over two nights clipped to one is 9,999 exactly;
    an odd total clipped unevenly rounds once per stay, never
    per night, so the pieces still sum near the whole.
    """
    if booked_nights <= 0:
        return 0
    return dc.ratio_round(total_cents * clipped_nights, booked_nights)


_BANQUET_GROUPS = {"kind": "b.kind", "space": "s.code", "package": "p.code"}
# The banquet conversion money tail, shared by the per-group
# figures and the totals that foot them.
_BANQUET_MONEY_FIELDS = ("guests", "total_cents", "live_total_cents", "live_paid_cents")


def banquet_conversion(
    conn: sqlite3.Connection,
    *,
    by: str = "kind",
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Banquet pipeline conversion by event cohort.

    Bookings whose event starts in the window, grouped by
    kind, space, or package. Conversion is confirmed plus
    completed over decided bookings (converted plus
    cancelled), so a live enquiry neither flatters nor sinks
    the rate; enquiry share and deposit coverage on live
    bookings state how much pipeline is still undecided and
    how much of it is actually paid for.
    """
    from ridgeward import validation

    grouping = validation.require_choice(by, "by", tuple(_BANQUET_GROUPS))
    start, end = cc.window(from_on, to_on)
    found = cc.query(
        conn,
        f"SELECT {_BANQUET_GROUPS[grouping]} AS grp, COUNT(*) AS bookings, "
        "COALESCE(SUM(b.status = 'enquiry'), 0) AS enquiries, "
        "COALESCE(SUM(b.status = 'confirmed'), 0) AS confirmed, "
        "COALESCE(SUM(b.status = 'completed'), 0) AS completed, "
        "COALESCE(SUM(b.status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(b.guests), 0) AS guests, "
        "COALESCE(SUM(b.total_cents), 0) AS total_cents, "
        "COALESCE(SUM(CASE WHEN b.status IN ('enquiry', 'confirmed') "
        "THEN b.total_cents ELSE 0 END), 0) AS live_total_cents, "
        "COALESCE(SUM(CASE WHEN b.status IN ('enquiry', 'confirmed') THEN "
        "(SELECT COALESCE(SUM(pay.amount_cents), 0) FROM banquet_payments pay "
        "WHERE pay.booking_id = b.id) ELSE 0 END), 0) AS live_paid_cents "
        "FROM banquet_bookings b JOIN banquet_spaces s ON s.id = b.space_id "
        "JOIN banquet_packages p ON p.id = b.package_id "
        "WHERE (? IS NULL OR date(b.starts_at) >= ?) "
        "AND (? IS NULL OR date(b.starts_at) <= ?) "
        f"GROUP BY {_BANQUET_GROUPS[grouping]} ORDER BY grp",
        (start, start, end, end),
    )
    rows: list[dict[str, object]] = []
    for entry in found:
        figures = {
            field: int(entry[field])
            for field in (
                "bookings",
                "enquiries",
                "confirmed",
                "completed",
                "cancelled",
                *_BANQUET_MONEY_FIELDS,
            )
        }
        converted = figures["confirmed"] + figures["completed"]
        decided = converted + figures["cancelled"]
        rows.append(
            {
                "group": str(entry["grp"]),
                **figures,
                "converted": converted,
                "conversion_bps": cc.bps(converted, decided),
                "enquiry_bps": cc.bps(figures["enquiries"], figures["bookings"]),
                "average_guests_x10": cc.average_x10(figures["guests"], figures["bookings"]),
                "average_total_cents": cc.per_unit(figures["total_cents"], figures["bookings"]),
                "live_balance_cents": figures["live_total_cents"] - figures["live_paid_cents"],
                "deposit_coverage_bps": cc.bps(
                    figures["live_paid_cents"], figures["live_total_cents"]
                ),
            }
        )
    totals = {
        field: sum(cc.num(row, field) for row in rows)
        for field in (
            "bookings",
            "enquiries",
            "converted",
            "cancelled",
            *_BANQUET_MONEY_FIELDS,
        )
    }
    totals["conversion_bps"] = cc.bps(
        totals["converted"], totals["converted"] + totals["cancelled"]
    )
    totals["deposit_coverage_bps"] = cc.bps(totals["live_paid_cents"], totals["live_total_cents"])
    return cc.window_payload(
        rows,
        totals,
        cc.attention_over(rows, "enquiry_bps", 5000),
        by=grouping,
        from_on=start,
        to_on=end,
    )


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
    totals = {
        field: sum(cc.num(row, field) for row in rows)
        for field in ("shift_minutes", "booked_minutes", "bookings", "guests", "net_cents")
    }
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
    totals = {
        field: sum(cc.num(row, field) for row in rows)
        for field in (
            "departures",
            "capacity_seats",
            "live_guests",
            "bookings",
            "net_cents",
            "empty_seats",
            "empty_seat_value_cents",
        )
    }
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
    totals = {
        field: sum(cc.num(row, field) for row in rows)
        for field in ("capacity", "space_days", "exits", "overstays", "net_cents")
    }
    totals["net_per_space_day_cents"] = cc.per_unit(totals["net_cents"], totals["space_days"])
    return cc.window_payload(
        rows,
        totals,
        sum(1 for row in rows if cc.num(row, "net_cents") < 0),
        from_on=cc.day_text(first),
        to_on=cc.day_text(last),
        days=days,
    )
