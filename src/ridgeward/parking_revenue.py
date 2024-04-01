"""Parking revenue and shuttle reports.

parking_reports covers summary and occupancy; this module
reports the money and the shuttle runs."""

from __future__ import annotations

import sqlite3

from ridgeward import dining_common as dc
from ridgeward import parking_schedules, parking_shuttle, timeutil, validation
from ridgeward.vocab_parking import LATE_RUN_MINUTES, ON_TIME_RUN_MINUTES, REVENUE_GROUPINGS

_REVENUE_FIELDS_TEXT = (
    "permit_cents refund_cents base_cents overstay_cents lost_ticket_cents tow_fee_cents"
)


_REVENUE_FIELDS: tuple[str, ...] = tuple(_REVENUE_FIELDS_TEXT.split())


def _blank_bucket() -> dict[str, int]:
    return dict.fromkeys(_REVENUE_FIELDS, 0)


def revenue(
    conn: sqlite3.Connection,
    *,
    by: str = "lot",
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Permit, exit, and tow money by lot or by day, refunds netted.

    An all-lots permit has no single lot to bill, so by-lot revenue
    carries it under ``ALL`` rather than smearing it across lots it
    may never have visited.
    """
    grouping = validation.require_choice(by, "by", REVENUE_GROUPINGS)
    start, end = (
        timeutil.format_date(day) if day else None for day in dc.date_range(from_on, to_on)
    )
    buckets: dict[str, dict[str, int]] = {}

    def add(group: str, field: str, cents: int) -> None:
        buckets.setdefault(group, _blank_bucket())[field] += cents

    permit_group = "COALESCE(l.code, 'ALL')" if grouping == "lot" else "p.sold_on"
    for row in conn.execute(
        f"SELECT {permit_group} AS grp, SUM(p.price_cents) AS cents "
        "FROM parking_permits p LEFT JOIN parking_lots l ON l.id = p.lot_id "
        "WHERE (? IS NULL OR p.sold_on >= ?) AND (? IS NULL OR p.sold_on <= ?) "
        f"GROUP BY {permit_group}",
        (start, start, end, end),
    ).fetchall():
        add(str(row["grp"]), "permit_cents", int(row["cents"]))
    refund_group = "COALESCE(l.code, 'ALL')" if grouping == "lot" else "p.refunded_on"
    for row in conn.execute(
        f"SELECT {refund_group} AS grp, SUM(p.refund_cents) AS cents "
        "FROM parking_permits p LEFT JOIN parking_lots l ON l.id = p.lot_id "
        "WHERE p.refunded_on IS NOT NULL "
        "AND (? IS NULL OR p.refunded_on >= ?) AND (? IS NULL OR p.refunded_on <= ?) "
        f"GROUP BY {refund_group}",
        (start, start, end, end),
    ).fetchall():
        add(str(row["grp"]), "refund_cents", int(row["cents"]))
    exit_group = "l.code" if grouping == "lot" else "date(e.exited_at)"
    for row in conn.execute(
        f"SELECT {exit_group} AS grp, SUM(e.base_cents) AS base_cents, "
        "SUM(e.overstay_cents) AS overstay_cents, "
        "SUM(e.lost_ticket_cents) AS lost_ticket_cents "
        "FROM parking_entries e JOIN parking_lots l ON l.id = e.lot_id "
        "WHERE e.status = 'exited' "
        "AND (? IS NULL OR date(e.exited_at) >= ?) "
        "AND (? IS NULL OR date(e.exited_at) <= ?) "
        f"GROUP BY {exit_group}",
        (start, start, end, end),
    ).fetchall():
        for field in ("base_cents", "overstay_cents", "lost_ticket_cents"):
            add(str(row["grp"]), field, int(row[field]))
    tow_group = "l.code" if grouping == "lot" else "date(i.resolved_at)"
    for row in conn.execute(
        f"SELECT {tow_group} AS grp, SUM(i.tow_fee_cents) AS cents "
        "FROM parking_incidents i JOIN parking_lots l ON l.id = i.lot_id "
        "WHERE i.status = 'towed' "
        "AND (? IS NULL OR date(i.resolved_at) >= ?) "
        "AND (? IS NULL OR date(i.resolved_at) <= ?) "
        f"GROUP BY {tow_group}",
        (start, start, end, end),
    ).fetchall():
        add(str(row["grp"]), "tow_fee_cents", int(row["cents"]))

    def finish(bucket: dict[str, int]) -> dict[str, object]:
        net = (
            bucket["permit_cents"]
            - bucket["refund_cents"]
            + bucket["base_cents"]
            + bucket["overstay_cents"]
            + bucket["lost_ticket_cents"]
            + bucket["tow_fee_cents"]
        )
        return {**bucket, "net_cents": net}

    rows = [{"group": key, **finish(buckets[key])} for key in sorted(buckets)]
    totals = {field: sum(bucket[field] for bucket in buckets.values()) for field in _REVENUE_FIELDS}
    return {
        "by": grouping,
        "from_on": start,
        "to_on": end,
        "rows": rows,
        "totals": finish(totals),
    }


def _average_x10(total: int, count: int) -> int:
    """Signed average in tenths, half up on magnitude: early stays early."""
    if not count:
        return 0
    magnitude = dc.ratio_round(abs(total) * 10, count)
    return -magnitude if total < 0 else magnitude


def shuttle_report(
    conn: sqlite3.Connection,
    *,
    route_code: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Runs, passengers, and delay per route against its schedules."""
    start_day, end_day = dc.date_range(from_on, to_on)
    start = timeutil.format_date(start_day) if start_day else None
    end = timeutil.format_date(end_day) if end_day else None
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
                "average_delay_minutes_x10": _average_x10(delay_total, completed),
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
