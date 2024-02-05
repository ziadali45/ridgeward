"""Tour occupancy and guide load reports.

Occupancy derives fullness from live guests against snapshotted
capacity, and guide load flags any guide over the daily
tour-minute ceiling however the day splits. Day summary and
revenue stay in tour_reports."""

from __future__ import annotations

import sqlite3

from ridgeward.dining_reports_common import dc
from ridgeward.tour_common import guests_subquery, unsigned_subquery
from ridgeward.tour_reports import _window
from ridgeward.vocab_tour import (
    MAX_GUIDE_MINUTES_PER_DAY,
)


def occupancy(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Per-departure fullness in a window, cancelled tours aside."""
    start, end = _window(from_on, to_on)
    rows = conn.execute(
        "SELECT t.code AS departure_code, p.code AS product_code, "
        "p.kind AS product_kind, t.starts_at AS starts_at, "
        "t.status AS status, t.capacity AS capacity, "
        "m.code AS guide_code, "
        + guests_subquery("t", "b.status IN ('booked', 'checked_in')")
        + " AS live_guests, "
        + guests_subquery("t", "b.status = 'checked_in'")
        + " AS checked_in_guests, "
        + unsigned_subquery("t")
        + " AS unsigned_bookings "
        "FROM tour_departures t "
        "JOIN tour_products p ON p.id = t.product_id "
        "JOIN members m ON m.id = t.guide_member_id "
        "WHERE t.status != 'cancelled' "
        "AND (? IS NULL OR date(t.starts_at) >= ?) "
        "AND (? IS NULL OR date(t.starts_at) <= ?) "
        "ORDER BY t.starts_at, t.code",
        (start, start, end, end),
    ).fetchall()
    report_rows: list[dict[str, object]] = []
    capacity_total = 0
    live_total = 0
    attention = 0
    for row in rows:
        capacity = int(row["capacity"])
        live = int(row["live_guests"])
        capacity_total += capacity
        live_total += live
        attention += int(row["unsigned_bookings"]) + (1 if row["status"] == "weather_hold" else 0)
        report_rows.append(
            {
                "departure_code": str(row["departure_code"]),
                "product_code": str(row["product_code"]),
                "product_kind": str(row["product_kind"]),
                "guide_code": str(row["guide_code"]),
                "starts_at": str(row["starts_at"]),
                "status": str(row["status"]),
                "capacity": capacity,
                "live_guests": live,
                "checked_in_guests": int(row["checked_in_guests"]),
                "unsigned_bookings": int(row["unsigned_bookings"]),
                "seats_left": capacity - live,
                "is_full": live >= capacity,
                "occupancy_pct_x10": dc.ratio_round(live * 1_000, capacity),
            }
        )
    return {
        "from_on": start,
        "to_on": end,
        "rows": report_rows,
        "departures": len(report_rows),
        "full_departures": sum(1 for entry in report_rows if entry["is_full"]),
        "capacity_total": capacity_total,
        "live_guests_total": live_total,
        "occupancy_pct_x10": (
            dc.ratio_round(live_total * 1_000, capacity_total) if capacity_total else 0
        ),
        "attention": attention,
    }


def guide_load(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Tour minutes and guests per guide per day, overloads flagged."""
    start, end = _window(from_on, to_on)
    rows = conn.execute(
        "SELECT m.code AS guide_code, m.name AS guide_name, "
        "date(t.starts_at) AS day, COUNT(*) AS departures, "
        "COALESCE(SUM(t.duration_minutes), 0) AS tour_minutes, "
        "COALESCE(SUM("
        + guests_subquery("t", "b.status IN ('booked', 'checked_in', 'no_show')")
        + "), 0) AS guests "
        "FROM tour_departures t JOIN members m ON m.id = t.guide_member_id "
        "WHERE t.status != 'cancelled' "
        "AND (? IS NULL OR date(t.starts_at) >= ?) "
        "AND (? IS NULL OR date(t.starts_at) <= ?) "
        "GROUP BY m.code, m.name, date(t.starts_at) "
        "ORDER BY day, tour_minutes DESC, m.code",
        (start, start, end, end),
    ).fetchall()
    report_rows: list[dict[str, object]] = []
    overloaded = 0
    for row in rows:
        minutes = int(row["tour_minutes"])
        over = minutes > MAX_GUIDE_MINUTES_PER_DAY
        overloaded += 1 if over else 0
        report_rows.append(
            {
                "guide_code": str(row["guide_code"]),
                "guide_name": str(row["guide_name"]),
                "day": str(row["day"]),
                "departures": int(row["departures"]),
                "tour_minutes": minutes,
                "guests": int(row["guests"]),
                "overloaded": over,
                "minutes_over": max(0, minutes - MAX_GUIDE_MINUTES_PER_DAY),
            }
        )
    return {
        "from_on": start,
        "to_on": end,
        "max_minutes_per_day": MAX_GUIDE_MINUTES_PER_DAY,
        "rows": report_rows,
        "guide_days": len(report_rows),
        "tour_minutes_total": sum(dc.num(entry, "tour_minutes") for entry in report_rows),
        "guests_total": sum(dc.num(entry, "guests") for entry in report_rows),
        "overloaded": overloaded,
    }
