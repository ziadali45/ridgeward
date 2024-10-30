"""Commerce lead-time report: how far ahead guests book.

Where exposure states obligations on an anchor date, this
leaf states shape over time. The one-answer summary over
every open obligation lives in ``commerce_summary``.
"""

from __future__ import annotations

import sqlite3

from ridgeward import commerce_common as cc

# Lead sources: area, then (booked_day, service_day) rows.
# Ticketing leads from sale to first validity and events
# from entry to start; the rest from record creation, which
# is when the booking entered the system.
_LEAD_SOURCES: tuple[tuple[str, str], ...] = (
    (
        "ticketing",
        "SELECT sold_on AS booked, valid_from AS service FROM ticket_sales s "
        "JOIN ticket_passes p ON p.id = s.pass_id",
    ),
    (
        "dining",
        "SELECT date(created_at) AS booked, date(starts_at) AS service FROM dining_reservations",
    ),
    (
        "lodge",
        "SELECT date(created_at) AS booked, check_in_on AS service FROM lodge_reservations",
    ),
    (
        "banquet",
        "SELECT date(created_at) AS booked, date(starts_at) AS service FROM banquet_bookings",
    ),
    (
        "spa",
        "SELECT date(created_at) AS booked, date(starts_at) AS service FROM spa_bookings",
    ),
    (
        "school",
        "SELECT date(created_at) AS booked, date(starts_at) AS service FROM lesson_bookings",
    ),
    (
        "tours",
        "SELECT date(b.created_at) AS booked, date(t.starts_at) AS service "
        "FROM tour_bookings b JOIN tour_departures t ON t.id = b.departure_id",
    ),
    (
        "events",
        "SELECT en.entered_on AS booked, date(e.starts_at) AS service "
        "FROM event_entries en JOIN events e ON e.id = en.event_id",
    ),
    (
        "kids",
        "SELECT date(created_at) AS booked, session_date AS service FROM kids_enrolments",
    ),
)


def lead_time(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """How far ahead guests book, per area, in exact days.

    Lead is service day less booked day; a same-day booking
    is zero and a backdated record states negative rather
    than being clipped into respectability. Buckets run
    same-day, 1-7, 8-30, 31-90, and 91-plus days, with mean
    and median stated in tenths beside the extremes.
    """
    from ridgeward import timeutil
    from ridgeward.vocab_commerce import LEAD_BUCKETS

    start, end = cc.window(from_on, to_on)
    rows: list[dict[str, object]] = []
    for area, sql in _LEAD_SOURCES:
        leads: list[int] = []
        for found in cc.query(conn, sql):
            service = str(found["service"])
            if (start and service < start) or (end and service > end):
                continue
            booked_day = timeutil.parse_stored_date(str(found["booked"]))
            leads.append((timeutil.parse_stored_date(service) - booked_day).days)
        buckets = cc.blank_buckets(LEAD_BUCKETS)
        for lead in leads:
            label = cc.lead_bucket(lead)
            buckets[label]["count"] += 1
            buckets[label]["cents"] += lead
        ordered = sorted(leads)
        median_x10 = 0
        if ordered:
            middle = len(ordered) // 2
            if len(ordered) % 2:
                median_x10 = ordered[middle] * 10
            else:
                median_x10 = (ordered[middle - 1] + ordered[middle]) * 5
        rows.append(
            {
                "area": area,
                "bookings": len(leads),
                "average_lead_days_x10": cc.average_x10(sum(leads), len(leads)),
                "median_lead_days_x10": median_x10,
                "min_lead_days": min(leads) if leads else 0,
                "max_lead_days": max(leads) if leads else 0,
                "same_day_bps": cc.bps(sum(1 for lead in leads if lead <= 0), len(leads)),
                "buckets": [
                    {"bucket": label, "count": figures["count"]}
                    for label, figures in buckets.items()
                ],
            }
        )
    totals = {
        "bookings": sum(cc.num(row, "bookings") for row in rows),
        "areas_with_bookings": sum(1 for row in rows if cc.num(row, "bookings")),
    }
    attention = sum(
        1 for row in rows if cc.num(row, "bookings") and cc.num(row, "min_lead_days") < 0
    )
    return cc.window_payload(rows, totals, attention, from_on=start, to_on=end)
