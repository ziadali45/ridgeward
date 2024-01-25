"""Spa utilisation and water-quality reports.

Utilisation divides booked minutes by operating minutes for rooms
and by shift minutes for therapists, in exact tenths of a percent.
Quality averages chemistry in tenths over the window and names
every pool with no check at all. Summary and revenue stay in
``spa_reports``. Both reports answer negative -- a room in
maintenance, out-of-range checks, unchecked pools -- as documented
there.
"""

from __future__ import annotations

import sqlite3

from ridgeward import dining_reports_common as drc
from ridgeward.dining_reports_common import dc
from ridgeward.spa_shifts import shift_minutes_in_window
from ridgeward.ticketing_common import num
from ridgeward.vocab_spa import OPERATING_MINUTES_PER_DAY


def _window_days(start: str | None, end: str | None) -> int:
    """Inclusive days in a report window, defaulting to today."""
    first, last = drc.window_span(start, end)
    return (last - first).days + 1


def utilisation(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Booked minutes against room and therapist capacity.

    Rooms divide by operating minutes per day across the
    window; therapists divide by their exact shift minutes
    starting in the window. Cancelled bookings hold nothing;
    no-shows held their slot and count.
    """
    start, end = dc.window_bounds(from_on, to_on)
    days = _window_days(start, end)
    room_capacity = OPERATING_MINUTES_PER_DAY * days
    room_rows: list[dict[str, object]] = []
    maintenance = 0
    for row in conn.execute(
        "SELECT r.code, r.kind, r.status, r.capacity, "
        "COALESCE(SUM(CASE WHEN b.id IS NOT NULL THEN b.duration_minutes "
        "ELSE 0 END), 0) AS booked_minutes, "
        "COUNT(b.id) AS bookings "
        "FROM spa_rooms r LEFT JOIN spa_bookings b ON b.room_id = r.id "
        "AND b.status != 'cancelled' "
        "AND (? IS NULL OR date(b.starts_at) >= ?) "
        "AND (? IS NULL OR date(b.starts_at) <= ?) "
        "GROUP BY r.code, r.kind, r.status, r.capacity ORDER BY r.code",
        (start, start, end, end),
    ).fetchall():
        booked = int(row["booked_minutes"])
        maintenance += 1 if row["status"] == "maintenance" else 0
        room_rows.append(
            {
                "room_code": str(row["code"]),
                "kind": str(row["kind"]),
                "status": str(row["status"]),
                "capacity": int(row["capacity"]),
                "bookings": int(row["bookings"]),
                "booked_minutes": booked,
                "capacity_minutes": room_capacity,
                "utilisation_pct_x10": dc.ratio_round(booked * 1_000, room_capacity),
            }
        )
    therapist_rows: list[dict[str, object]] = []
    for row in conn.execute(
        "SELECT th.id, th.code, th.status, "
        "COALESCE(SUM(CASE WHEN b.id IS NOT NULL THEN b.duration_minutes "
        "ELSE 0 END), 0) AS booked_minutes, COUNT(b.id) AS bookings "
        "FROM spa_therapists th LEFT JOIN spa_bookings b "
        "ON b.therapist_id = th.id AND b.status != 'cancelled' "
        "AND (? IS NULL OR date(b.starts_at) >= ?) "
        "AND (? IS NULL OR date(b.starts_at) <= ?) "
        "GROUP BY th.id, th.code, th.status ORDER BY th.code",
        (start, start, end, end),
    ).fetchall():
        booked = int(row["booked_minutes"])
        shift_minutes = shift_minutes_in_window(conn, int(row["id"]), start, end)
        therapist_rows.append(
            {
                "therapist_code": str(row["code"]),
                "status": str(row["status"]),
                "bookings": int(row["bookings"]),
                "booked_minutes": booked,
                "shift_minutes": shift_minutes,
                "utilisation_pct_x10": (
                    dc.ratio_round(booked * 1_000, shift_minutes) if shift_minutes else 0
                ),
            }
        )
    return {
        "from_on": start,
        "to_on": end,
        "days": days,
        "operating_minutes_per_day": OPERATING_MINUTES_PER_DAY,
        "rooms": room_rows,
        "therapists": therapist_rows,
        "booked_minutes_total": sum(num(row, "booked_minutes") for row in room_rows),
        "attention": maintenance,
    }


def quality(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Water chemistry per pool over a window, in exact tenths.

    Averages round half up on the tenths figures themselves.
    A pool with no check in the window is named unchecked --
    silence is not clean water -- and counts as attention
    alongside every out-of-range check.
    """
    start, end = dc.window_bounds(from_on, to_on)
    rows: list[dict[str, object]] = []
    unchecked = 0
    out_total = 0
    for row in conn.execute(
        "SELECT r.code, r.status, COUNT(w.id) AS checks, "
        "COALESCE(SUM(CASE WHEN w.in_range = 1 THEN 1 ELSE 0 END), 0) "
        "AS in_range_checks, "
        "COALESCE(SUM(CASE WHEN w.in_range = 0 THEN 1 ELSE 0 END), 0) "
        "AS out_of_range_checks, "
        "COALESCE(SUM(w.chlorine_x10), 0) AS chlorine_sum, "
        "COALESCE(SUM(w.ph_x10), 0) AS ph_sum, "
        "MIN(w.chlorine_x10) AS chlorine_min_x10, "
        "MAX(w.chlorine_x10) AS chlorine_max_x10, "
        "MIN(w.ph_x10) AS ph_min_x10, MAX(w.ph_x10) AS ph_max_x10 "
        "FROM spa_rooms r LEFT JOIN spa_water_checks w ON w.room_id = r.id "
        "AND (? IS NULL OR date(w.checked_at) >= ?) "
        "AND (? IS NULL OR date(w.checked_at) <= ?) "
        "WHERE r.kind = 'pool' GROUP BY r.code, r.status ORDER BY r.code",
        (start, start, end, end),
    ).fetchall():
        checks = int(row["checks"])
        out = int(row["out_of_range_checks"])
        out_total += out
        unchecked += 1 if checks == 0 else 0
        rows.append(
            {
                "room_code": str(row["code"]),
                "status": str(row["status"]),
                "checks": checks,
                "in_range_checks": int(row["in_range_checks"]),
                "out_of_range_checks": out,
                "avg_chlorine_x10": (
                    dc.ratio_round(int(row["chlorine_sum"]), checks) if checks else None
                ),
                "avg_ph_x10": dc.ratio_round(int(row["ph_sum"]), checks) if checks else None,
                "chlorine_min_x10": row["chlorine_min_x10"],
                "chlorine_max_x10": row["chlorine_max_x10"],
                "ph_min_x10": row["ph_min_x10"],
                "ph_max_x10": row["ph_max_x10"],
                "unchecked": checks == 0,
            }
        )
    return {
        "from_on": start,
        "to_on": end,
        "rows": rows,
        "pools": len(rows),
        "checks_total": sum(num(row, "checks") for row in rows),
        "out_of_range_total": out_total,
        "unchecked_pools": unchecked,
        "attention": out_total + unchecked,
    }
