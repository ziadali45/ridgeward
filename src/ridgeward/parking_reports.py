"""Parking and shuttle reports: summary, occupancy, revenue, shuttle.

Every figure is an exact integer -- cents, spaces, vehicles,
passengers, minutes -- from batch aggregate queries, never a
per-row lookup. Revenue reads the charges stored at exit, refund,
and tow time, so repricing a lot never rewrites a settled day;
refunds subtract on the day they were paid back, not the day the
permit was sold.

Problem reports answer negative: a summary with a full lot, an open
incident, or a cancelled or badly late run, an occupancy report
with any lot full, and a shuttle report with cancellations or late
runs exit 1 so the desk sees them in the exit code.
"""

from __future__ import annotations

import sqlite3

from ridgeward import parking_lots, parking_shuttle, timeutil, validation
from ridgeward.parking_common import as_of_date, date_range, num, pct_x10, ratio_round
from ridgeward.vocab_parking import (
    LATE_RUN_MINUTES,
    ON_TIME_RUN_MINUTES,
    PERMIT_KINDS,
    REVENUE_GROUPINGS,
)

_SUMMARY_SQL = (
    "WITH d AS (SELECT ? AS day) SELECT "
    "(SELECT COUNT(*) FROM parking_lots) AS lots_total, "
    "(SELECT COUNT(*) FROM parking_lots WHERE status = 'open') AS lots_open, "
    "(SELECT COUNT(*) FROM parking_lots WHERE status = 'closed') AS lots_closed, "
    "(SELECT COUNT(*) FROM parking_lots WHERE status = 'maintenance') "
    "AS lots_maintenance, "
    "(SELECT COALESCE(SUM(capacity), 0) FROM parking_lots WHERE status = 'open') "
    "AS open_capacity, "
    "(SELECT COALESCE(SUM(ev_spaces), 0) FROM parking_lots WHERE status = 'open') "
    "AS open_ev_spaces, "
    "(SELECT COALESCE(SUM(accessible_spaces), 0) FROM parking_lots "
    "WHERE status = 'open') AS open_accessible_spaces, "
    "(SELECT COUNT(*) FROM parking_entries WHERE status = 'inside') AS vehicles_inside, "
    "(SELECT COUNT(*) FROM parking_entries, d WHERE date(entered_at) = d.day) "
    "AS entries_on_day, "
    "(SELECT COUNT(*) FROM parking_entries, d WHERE date(exited_at) = d.day "
    "AND status = 'exited') AS exits_on_day, "
    "(SELECT COUNT(*) FROM parking_entries, d WHERE date(exited_at) = d.day "
    "AND status = 'towed') AS towed_on_day, "
    "(SELECT COUNT(*) FROM parking_entries, d WHERE date(exited_at) = d.day "
    "AND overstay_minutes > 0) AS overstays_on_day, "
    "(SELECT COUNT(*) FROM parking_entries, d WHERE date(exited_at) = d.day "
    "AND lost_ticket = 1) AS lost_tickets_on_day, "
    "(SELECT COALESCE(SUM(fee_cents), 0) FROM parking_entries, d "
    "WHERE date(exited_at) = d.day AND status = 'exited') AS exit_fee_cents_on_day, "
    "(SELECT COALESCE(SUM(overstay_cents), 0) FROM parking_entries, d "
    "WHERE date(exited_at) = d.day) AS overstay_cents_on_day, "
    "(SELECT COUNT(*) FROM parking_permits, d WHERE status = 'active' "
    "AND valid_from <= d.day AND valid_until >= d.day) AS permits_active_on_day, "
    "(SELECT COUNT(*) FROM parking_permits, d WHERE sold_on = d.day) "
    "AS permits_sold_on_day, "
    "(SELECT COALESCE(SUM(price_cents), 0) FROM parking_permits, d "
    "WHERE sold_on = d.day) AS permit_cents_on_day, "
    "(SELECT COALESCE(SUM(refund_cents), 0) FROM parking_permits, d "
    "WHERE refunded_on = d.day) AS refund_cents_on_day, "
    "(SELECT COUNT(*) FROM parking_incidents WHERE status = 'open') "
    "AS incidents_open, "
    "(SELECT COUNT(*) FROM parking_incidents, d WHERE date(occurred_at) = d.day) "
    "AS incidents_on_day, "
    "(SELECT COALESCE(SUM(tow_fee_cents), 0) FROM parking_incidents, d "
    "WHERE status = 'towed' AND date(resolved_at) = d.day) AS tow_fee_cents_on_day, "
    "(SELECT COUNT(*) FROM shuttle_routes WHERE status = 'active') AS routes_active, "
    "(SELECT COUNT(*) FROM shuttle_runs, d WHERE date(scheduled_start) = d.day) "
    "AS runs_on_day, "
    "(SELECT COUNT(*) FROM shuttle_runs, d WHERE date(scheduled_start) = d.day "
    "AND status = 'completed') AS runs_completed_on_day, "
    "(SELECT COUNT(*) FROM shuttle_runs, d WHERE date(scheduled_start) = d.day "
    "AND status = 'cancelled') AS runs_cancelled_on_day, "
    "(SELECT COALESCE(SUM(boarded), 0) FROM shuttle_runs, d "
    "WHERE date(scheduled_start) = d.day AND status = 'completed') "
    "AS passengers_on_day, "
    "(SELECT COUNT(*) FROM shuttle_runs, d WHERE date(scheduled_start) = d.day "
    f"AND status = 'completed' AND delay_minutes > {LATE_RUN_MINUTES}) "
    "AS late_runs_on_day"
)
_SUMMARY_FIELDS_TEXT = (
    "lots_total lots_open lots_closed lots_maintenance open_capacity "
    "open_ev_spaces open_accessible_spaces vehicles_inside entries_on_day "
    "exits_on_day towed_on_day overstays_on_day lost_tickets_on_day "
    "exit_fee_cents_on_day overstay_cents_on_day permits_active_on_day "
    "permits_sold_on_day permit_cents_on_day refund_cents_on_day "
    "incidents_open incidents_on_day tow_fee_cents_on_day routes_active "
    "runs_on_day runs_completed_on_day runs_cancelled_on_day "
    "passengers_on_day late_runs_on_day"
)


def summary(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    day = as_of_date(as_of)
    day_text = timeutil.format_date(day)
    row = conn.execute(_SUMMARY_SQL, (day_text,)).fetchone()
    report: dict[str, object] = {"as_of": day_text}
    for field in _SUMMARY_FIELDS_TEXT.split():
        report[field] = int(row[field])
    lots = parking_lots.list_lots(conn)
    lots_full = sum(1 for lot in lots if lot["is_full"])
    report["lots_full"] = lots_full
    report["free_spaces"] = sum(num(lot, "free_spaces") for lot in lots)
    report["occupancy_pct_x10"] = pct_x10(
        num(report, "vehicles_inside"), sum(num(lot, "capacity") for lot in lots)
    )
    by_kind = dict.fromkeys(PERMIT_KINDS, 0)
    for kind_row in conn.execute(
        "SELECT kind, COUNT(*) AS n FROM parking_permits "
        "WHERE status = 'active' AND valid_from <= ? AND valid_until >= ? GROUP BY kind",
        (day_text, day_text),
    ).fetchall():
        by_kind[str(kind_row["kind"])] = int(kind_row["n"])
    report["permits_active_by_kind_on_day"] = by_kind
    report["net_cents_on_day"] = (
        num(report, "permit_cents_on_day")
        - num(report, "refund_cents_on_day")
        + num(report, "exit_fee_cents_on_day")
        + num(report, "tow_fee_cents_on_day")
    )
    report["attention"] = (
        lots_full
        + num(report, "incidents_open")
        + num(report, "runs_cancelled_on_day")
        + num(report, "late_runs_on_day")
    )
    return report


def occupancy(conn: sqlite3.Connection, *, lot_code: str | None = None) -> dict[str, object]:
    """Live occupancy per lot, full lots answering negative."""
    lots = [parking_lots.get_lot(conn, lot_code)] if lot_code else parking_lots.list_lots(conn)
    rows = [
        {
            "lot_code": lot["code"],
            "status": lot["status"],
            "capacity": lot["capacity"],
            "occupancy": lot["occupancy"],
            "free_spaces": lot["free_spaces"],
            "is_full": lot["is_full"],
            "occupancy_pct_x10": lot["occupancy_pct_x10"],
            "ev_inside": lot["ev_inside"],
            "ev_free": lot["ev_free"],
            "accessible_inside": lot["accessible_inside"],
            "accessible_free": lot["accessible_free"],
            "standard_inside": lot["standard_inside"],
            "standard_spaces": lot["standard_spaces"],
        }
        for lot in lots
    ]
    capacity = sum(num(row, "capacity") for row in rows)
    inside = sum(num(row, "occupancy") for row in rows)
    return {
        "rows": rows,
        "lots": len(rows),
        "lots_full": sum(1 for row in rows if row["is_full"]),
        "capacity": capacity,
        "occupancy": inside,
        "free_spaces": capacity - inside,
        "occupancy_pct_x10": pct_x10(inside, capacity),
        "attention": sum(1 for row in rows if row["is_full"]),
    }


_REVENUE_FIELDS = (
    "permit_cents",
    "refund_cents",
    "base_cents",
    "overstay_cents",
    "lost_ticket_cents",
    "tow_fee_cents",
)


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
    start_day, end_day = date_range(from_on, to_on)
    start = timeutil.format_date(start_day) if start_day else None
    end = timeutil.format_date(end_day) if end_day else None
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
    totals = _blank_bucket()
    for bucket in buckets.values():
        for field in _REVENUE_FIELDS:
            totals[field] += bucket[field]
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
    magnitude = ratio_round(abs(total) * 10, count)
    return -magnitude if total < 0 else magnitude


def shuttle_report(
    conn: sqlite3.Connection,
    *,
    route_code: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Runs, passengers, and delay per route against its schedules."""
    start_day, end_day = date_range(from_on, to_on)
    start = timeutil.format_date(start_day) if start_day else None
    end = timeutil.format_date(end_day) if end_day else None
    routes = (
        [parking_shuttle.get_route(conn, route_code)]
        if route_code
        else parking_shuttle.list_routes(conn)
    )
    rows: list[dict[str, object]] = []
    for route in routes:
        schedules = parking_shuttle.list_schedules(conn, route_code=str(route["code"]))
        stats = conn.execute(
            "SELECT COUNT(*) AS runs, "
            "SUM(status = 'completed') AS completed, "
            "SUM(status = 'cancelled') AS cancelled, "
            "SUM(status = 'scheduled') AS scheduled, "
            "COALESCE(SUM(CASE WHEN status = 'completed' THEN boarded END), 0) "
            "AS boarded, "
            "COALESCE(SUM(CASE WHEN status = 'completed' THEN alighted END), 0) "
            "AS alighted, "
            "COALESCE(SUM(CASE WHEN status = 'completed' THEN seats END), 0) "
            "AS seats_offered, "
            "COALESCE(SUM(CASE WHEN status = 'completed' THEN delay_minutes END), 0) "
            "AS delay_total, "
            f"SUM(status = 'completed' AND delay_minutes > {LATE_RUN_MINUTES}) "
            "AS late_runs, "
            f"SUM(status = 'completed' AND delay_minutes <= {ON_TIME_RUN_MINUTES}) "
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
                "departures_per_day": sum(num(s, "departures") for s in schedules),
                "runs": int(stats["runs"]),
                "runs_completed": completed,
                "runs_cancelled": int(stats["cancelled"] or 0),
                "runs_scheduled": int(stats["scheduled"] or 0),
                "boarded": boarded,
                "alighted": int(stats["alighted"]),
                "seats_offered": seats_offered,
                "load_pct_x10": pct_x10(boarded, seats_offered),
                "delay_minutes_total": delay_total,
                "average_delay_minutes_x10": _average_x10(delay_total, completed),
                "late_runs": int(stats["late_runs"] or 0),
                "on_time_runs": int(stats["on_time_runs"] or 0),
            }
        )
    attention = sum(num(row, "runs_cancelled") + num(row, "late_runs") for row in rows)
    return {
        "from_on": start,
        "to_on": end,
        "rows": rows,
        "runs_completed": sum(num(row, "runs_completed") for row in rows),
        "runs_cancelled": sum(num(row, "runs_cancelled") for row in rows),
        "boarded": sum(num(row, "boarded") for row in rows),
        "late_runs": sum(num(row, "late_runs") for row in rows),
        "attention": attention,
    }
