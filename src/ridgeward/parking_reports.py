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

from ridgeward import dining_common as dc
from ridgeward import parking_lots, timeutil
from ridgeward.vocab_parking import LATE_RUN_MINUTES, PERMIT_KINDS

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
    day_text = timeutil.format_date(dc.as_of_date(as_of))
    row = conn.execute(_SUMMARY_SQL, (day_text,)).fetchone()
    report: dict[str, object] = {"as_of": day_text}
    report.update({field: int(row[field]) for field in _SUMMARY_FIELDS_TEXT.split()})
    lots = parking_lots.list_lots(conn)
    lots_full = sum(1 for lot in lots if lot["is_full"])
    report["lots_full"] = lots_full
    report["free_spaces"] = sum(dc.num(lot, "free_spaces") for lot in lots)
    report["occupancy_pct_x10"] = dc.pct_x10(
        dc.num(report, "vehicles_inside"), sum(dc.num(lot, "capacity") for lot in lots)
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
        dc.num(report, "permit_cents_on_day")
        - dc.num(report, "refund_cents_on_day")
        + dc.num(report, "exit_fee_cents_on_day")
        + dc.num(report, "tow_fee_cents_on_day")
    )
    report["attention"] = (
        lots_full
        + dc.num(report, "incidents_open")
        + dc.num(report, "runs_cancelled_on_day")
        + dc.num(report, "late_runs_on_day")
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
    capacity = sum(dc.num(row, "capacity") for row in rows)
    inside = sum(dc.num(row, "occupancy") for row in rows)
    return {
        "rows": rows,
        "lots": len(rows),
        "lots_full": sum(1 for row in rows if row["is_full"]),
        "capacity": capacity,
        "occupancy": inside,
        "free_spaces": capacity - inside,
        "occupancy_pct_x10": dc.pct_x10(inside, capacity),
        "attention": sum(1 for row in rows if row["is_full"]),
    }
