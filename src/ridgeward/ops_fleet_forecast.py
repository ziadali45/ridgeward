"""Fleet workshop mix and maintenance forecast reports.

Split from ``ops_fleet_reports``: parts/labour mix and the
maintenance forecast read workshop and inspection registers;
cost-per-hour, fuel anomalies, and backlog stay there."""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import ops_analytics_common as oc


def fleet_parts_labour_mix(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Parts versus labour cents per vehicle, with implied labour rate.

    Labour is dated by worked day; parts join through their work
    order's opened day, the only date parts carry. A vehicle whose
    spend is at least eighty-five percent labour is usually a
    diagnosis problem, not a parts problem, and needs attention.
    """
    start, end = oc.window(from_on, to_on)
    bounds = oc.bounds(start, end)
    rows = conn.execute(
        "SELECT v.code AS vehicle_code, "
        "(SELECT COALESCE(SUM(p.total_cents), 0) FROM fleet_work_parts p "
        "JOIN fleet_work_orders w ON w.id = p.work_id WHERE w.vehicle_id = v.id "
        "AND (? IS NULL OR w.opened_on >= ?) AND (? IS NULL OR w.opened_on <= ?)) "
        "AS parts_cents, "
        "(SELECT COALESCE(SUM(l.total_cents), 0) FROM fleet_work_labour l "
        "JOIN fleet_work_orders w ON w.id = l.work_id WHERE w.vehicle_id = v.id "
        "AND (? IS NULL OR l.worked_on >= ?) AND (? IS NULL OR l.worked_on <= ?)) "
        "AS labour_cents, "
        "(SELECT COALESCE(SUM(l.minutes), 0) FROM fleet_work_labour l "
        "JOIN fleet_work_orders w ON w.id = l.work_id WHERE w.vehicle_id = v.id "
        "AND (? IS NULL OR l.worked_on >= ?) AND (? IS NULL OR l.worked_on <= ?)) "
        "AS labour_minutes "
        "FROM vehicles v WHERE v.status != 'retired' ORDER BY v.code",
        bounds + bounds + bounds,
    ).fetchall()
    vehicles: list[dict[str, object]] = []
    attention = 0
    for row in rows:
        parts, labour = int(row["parts_cents"]), int(row["labour_cents"])
        minutes = int(row["labour_minutes"])
        share = oc.pct_x100(labour, parts + labour)
        flagged = share is not None and share >= 8500
        attention += 1 if flagged else 0
        vehicles.append(
            {
                "vehicle_code": str(row["vehicle_code"]),
                "parts_cents": parts,
                "labour_cents": labour,
                "total_cents": parts + labour,
                "labour_minutes": minutes,
                "labour_share_pct_x100": share,
                "implied_labour_cents_per_hour_x100": oc.scaled_x100(labour * 60, minutes),
                "needs_attention": flagged,
            }
        )
    return oc.windowed(start, end, attention, vehicles=vehicles)


def fleet_maintenance_forecast(
    conn: sqlite3.Connection, *, as_of: str | None = None, within_days: int | None = None
) -> dict[str, object]:
    """Scheduled maintenance forecast by date and odometer, whichever bites.

    A record is overdue when its due date passed or the vehicle
    already reached its due odometer; otherwise it is due soon by
    days or by remaining kilometres. ``attention`` counts overdue.
    """
    day = oc.as_of_day(as_of)
    horizon = oc.bounded(within_days, "within_days", default=30, minimum=0, maximum=365)
    rows = conn.execute(
        "SELECT v.code AS vehicle_code, v.odometer_km, m.kind, m.due_on, "
        "m.due_odometer_km FROM maintenance_records m "
        "JOIN vehicles v ON v.id = m.vehicle_id "
        "WHERE m.status = 'scheduled' AND v.status != 'retired' "
        "ORDER BY v.code, m.due_on"
    ).fetchall()
    entries: list[dict[str, object]] = []
    attention = 0
    for row in rows:
        due_on = row["due_on"]
        days = (date.fromisoformat(str(due_on)) - day).days if due_on else None
        due_odo = row["due_odometer_km"]
        km_left = int(due_odo) - int(row["odometer_km"]) if due_odo is not None else None
        overdue = (days is not None and days < 0) or (km_left is not None and km_left <= 0)
        soon = (days is not None and days <= horizon) or (km_left is not None and km_left <= 500)
        if not overdue and not soon:
            continue
        attention += 1 if overdue else 0
        entries.append(
            {
                "vehicle_code": str(row["vehicle_code"]),
                "kind": str(row["kind"]),
                "due_on": due_on,
                "days_until_due": days,
                "due_odometer_km": due_odo,
                "km_remaining": km_left,
                "state": "overdue" if overdue else "due_soon",
            }
        )
    entries.sort(
        key=lambda e: (
            e["state"] != "overdue",
            int(str(e["days_until_due"])) if e["days_until_due"] is not None else 99999,
            str(e["vehicle_code"]),
        )
    )
    return oc.dated(day, attention, within_days=horizon, entries=entries)
