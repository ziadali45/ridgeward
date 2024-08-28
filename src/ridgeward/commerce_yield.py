"""Commerce yield reports: revenue against the capacity that made it.

Occupancy alone flatters a cheap full house and ADR alone
flatters an empty expensive one, so every yield leaf states
the capacity denominator beside the money: available
room-nights, departure seats, therapist hours, lot spaces,
venue seats. Windows are required at both ends wherever a
denominator divides by days, and stays are clipped to the
window so a long booking cannot inflate a short report.
Same-day capacity (spa, tour, parking) lives in
``commerce_yield_day``.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import commerce_common as cc
from ridgeward import dining_common as dc
from ridgeward import timeutil


def lodge_yield(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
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
    totals = cc.row_totals(
        rows,
        (
            "rooms",
            "available_nights",
            "reservations",
            "sold_nights",
            "guest_nights",
            "room_cents",
        ),
    )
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


# The banquet conversion money tail, shared by the per-group
# figures and the totals that foot them.
