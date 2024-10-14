"""Shuttle report: runs, passengers, and delay per route.

Parking money stays in ``parking_revenue``; this module reads
the shuttle operation back against its schedules -- completed,
cancelled, and scheduled runs, boarded against seats offered,
and delay split into late and on-time by the stated thresholds.
"""

from __future__ import annotations

import sqlite3

from ridgeward import dining_common as dc
from ridgeward import parking_schedules, parking_shuttle
from ridgeward.vocab_parking import LATE_RUN_MINUTES, ON_TIME_RUN_MINUTES


def shuttle_report(
    conn: sqlite3.Connection, *, route_code: str | None = None, from_on: str | None = None,
    to_on: str | None = None
) -> dict[str, object]:
    """Runs, passengers, and delay per route against its schedules."""
    start, end = dc.window_bounds(from_on, to_on)
    routes = (
        [parking_shuttle.get_route(conn, route_code)]
        if route_code
        else parking_shuttle.list_routes(conn)
    )
    rows: list[dict[str, object]] = []
    for route in routes:
        schedules = parking_schedules.list_schedules(conn, route_code=str(route["code"]))
        stats = conn.execute(
            "SELECT COUNT(*) AS runs, "
            "SUM(ru.status = 'completed') AS completed, "
            "SUM(ru.status = 'cancelled') AS cancelled, "
            "SUM(ru.status = 'scheduled') AS scheduled, "
            "COALESCE(SUM(CASE WHEN ru.status = 'completed' THEN boarded END), 0) "
            "AS boarded, "
            "COALESCE(SUM(CASE WHEN ru.status = 'completed' THEN alighted END), 0) "
            "AS alighted, "
            "COALESCE(SUM(CASE WHEN ru.status = 'completed' THEN seats END), 0) "
            "AS seats_offered, "
            "COALESCE(SUM(CASE WHEN ru.status = 'completed' THEN delay_minutes END), 0) "
            "AS delay_total, "
            f"SUM(ru.status = 'completed' AND ru.delay_minutes > {LATE_RUN_MINUTES}) "
            "AS late_runs, "
            f"SUM(ru.status = 'completed' AND ru.delay_minutes <= {ON_TIME_RUN_MINUTES}) "
            "AS on_time_runs "
            "FROM shuttle_runs ru JOIN shuttle_routes r ON r.id = ru.route_id "
            "WHERE r.code = ? "
            "AND (? IS NULL OR date(ru.scheduled_start) >= ?) "
            "AND (? IS NULL OR date(ru.scheduled_start) <= ?)",
            (route["code"], start, start, end, end),
        ).fetchone()
        completed = int(stats["completed"] or 0)
        boarded = int(stats["boarded"])
        seats_offered = int(stats["seats_offered"])
        delay_total = int(stats["delay_total"])
        rows.append(
            {
                "route_code": route["code"],
                "status": route["status"],
                "stops": route["stops_count"],
                "schedules": len(schedules),
                "departures_per_day": sum(dc.num(s, "departures") for s in schedules),
                "runs": int(stats["runs"]),
                "runs_completed": completed,
                "runs_cancelled": int(stats["cancelled"] or 0),
                "runs_scheduled": int(stats["scheduled"] or 0),
                "boarded": boarded,
                "alighted": int(stats["alighted"]),
                "seats_offered": seats_offered,
                "load_pct_x10": dc.pct_x10(boarded, seats_offered),
                "delay_minutes_total": delay_total,
                "average_delay_minutes_x10": dc.average_x10(delay_total, completed),
                "late_runs": int(stats["late_runs"] or 0),
                "on_time_runs": int(stats["on_time_runs"] or 0),
            }
        )
    attention = sum(dc.num(row, "runs_cancelled") + dc.num(row, "late_runs") for row in rows)
    return {
        "from_on": start,
        "to_on": end,
        "rows": rows,
        "runs_completed": sum(dc.num(row, "runs_completed") for row in rows),
        "runs_cancelled": sum(dc.num(row, "runs_cancelled") for row in rows),
        "boarded": sum(dc.num(row, "boarded") for row in rows),
        "late_runs": sum(dc.num(row, "late_runs") for row in rows),
        "attention": attention,
    }
