"""Fleet analytics: cost per hour, fuel anomalies, workshop load.

Fuel logs carry exact tenths of a litre, cents, odometer, and
engine hours; workshop labour and parts carry exact cents. These
reports divide only where the register states both sides.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from statistics import median

from ridgeward import ops_analytics_common as oc


def fleet_cost_per_hour_trend(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Monthly fleet cost per engine hour, with month-on-month change.

    Cost is fuel cents plus workshop labour cents dated in the
    month; hours are the engine-hour span across that month's fuel
    logs. A month with cost but no hour span reports a null rate
    rather than dividing by zero. ``attention`` counts months
    whose rate rose more than a quarter over the previous month.
    """
    start, end = oc.window(from_on, to_on)
    bounds = (oc.stamp(start), oc.stamp(start), oc.stamp(end), oc.stamp(end))
    fuel = conn.execute(
        "SELECT substr(logged_at, 1, 7) AS month, SUM(cost_cents) AS fuel_cents, "
        "MAX(engine_hours) - MIN(engine_hours) AS hour_span FROM fuel_logs "
        "WHERE (? IS NULL OR date(logged_at) >= ?) AND (? IS NULL OR date(logged_at) <= ?) "
        "GROUP BY month ORDER BY month",
        bounds,
    ).fetchall()
    labour = conn.execute(
        "SELECT substr(worked_on, 1, 7) AS month, SUM(total_cents) AS labour_cents "
        "FROM fleet_work_labour WHERE worked_on IS NOT NULL "
        "AND (? IS NULL OR worked_on >= ?) AND (? IS NULL OR worked_on <= ?) "
        "GROUP BY month",
        bounds,
    ).fetchall()
    labour_by_month = {str(row["month"]): int(row["labour_cents"]) for row in labour}
    months: list[dict[str, object]] = []
    attention = 0
    previous: int | None = None
    for row in fuel:
        month = str(row["month"])
        fuel_cents = int(row["fuel_cents"])
        labour_cents = labour_by_month.get(month, 0)
        span = int(row["hour_span"] or 0)
        rate = oc.scaled_x100(fuel_cents + labour_cents, span)
        change = (
            oc.pct_x100(rate - previous, previous)
            if rate is not None and previous not in (None, 0)
            else None
        )
        flagged = change is not None and change > 2500
        attention += 1 if flagged else 0
        months.append(
            {
                "month": month,
                "fuel_cents": fuel_cents,
                "labour_cents": labour_cents,
                "total_cents": fuel_cents + labour_cents,
                "engine_hour_span": span,
                "cents_per_engine_hour_x100": rate,
                "change_pct_x100": change,
                "needs_attention": flagged,
            }
        )
        if rate is not None:
            previous = rate
    return {
        "from_on": oc.stamp(start),
        "to_on": oc.stamp(end),
        "months": months,
        "attention": attention,
    }


def fleet_fuel_anomalies(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Fill-to-fill consumption segments that break from the median.

    Each fill after the first prices the distance since the
    previous fill: litres per hundred kilometres, exact. A segment
    above one and a half times its vehicle's median segment is an
    anomaly -- leak, theft, misread meter, or a genuinely brutal
    week -- and ``attention`` counts them.
    """
    start, end = oc.window(from_on, to_on)
    bounds = (oc.stamp(start), oc.stamp(start), oc.stamp(end), oc.stamp(end))
    rows = conn.execute(
        "SELECT v.code AS vehicle_code, f.logged_at, f.litres_tenths, f.odometer_km "
        "FROM fuel_logs f JOIN vehicles v ON v.id = f.vehicle_id "
        "WHERE (? IS NULL OR date(f.logged_at) >= ?) "
        "AND (? IS NULL OR date(f.logged_at) <= ?) "
        "ORDER BY v.code, f.logged_at, f.id",
        bounds,
    ).fetchall()
    segments: list[dict[str, object]] = []
    previous: dict[str, tuple[int, str]] = {}
    rates: dict[str, list[int]] = {}
    for row in rows:
        code = str(row["vehicle_code"])
        odo = int(row["odometer_km"])
        if code in previous:
            distance = odo - previous[code][0]
            if distance > 0:
                rate = oc.scaled_x100(int(row["litres_tenths"]) * 10, distance)
                assert rate is not None
                rates.setdefault(code, []).append(rate)
                segments.append(
                    {
                        "vehicle_code": code,
                        "from_at": previous[code][1],
                        "to_at": str(row["logged_at"]),
                        "distance_km": distance,
                        "litres_tenths": int(row["litres_tenths"]),
                        "litres_per_100km_x100": rate,
                        "anomaly": False,
                    }
                )
        previous[code] = (odo, str(row["logged_at"]))
    medians = {code: int(median(values)) for code, values in rates.items()}
    attention = 0
    for segment in segments:
        rate = int(str(segment["litres_per_100km_x100"]))
        middle = medians[str(segment["vehicle_code"])]
        segment["median_litres_per_100km_x100"] = middle
        segment["anomaly"] = rate * 2 > middle * 3
        attention += 1 if segment["anomaly"] else 0
    return {
        "from_on": oc.stamp(start),
        "to_on": oc.stamp(end),
        "segments": segments,
        "attention": attention,
    }


def fleet_work_backlog(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    """Open workshop orders aged by priority.

    ``attention`` counts critical orders open more than a week and
    any order open more than thirty days -- the two shapes of
    workshop drift a manager should chase first.
    """
    day = oc.as_of_day(as_of)
    rows = conn.execute(
        "SELECT priority, opened_on FROM fleet_work_orders WHERE status = 'open'"
    ).fetchall()
    order = ("critical", "high", "normal", "low")
    stats = {
        name: {"priority": name, "orders": 0, "oldest_age_days": None, "over_30_days": 0}
        for name in order
    }
    attention = 0
    for row in rows:
        age = (day - date.fromisoformat(str(row["opened_on"]))).days
        entry = stats.setdefault(
            str(row["priority"]),
            {
                "priority": str(row["priority"]),
                "orders": 0,
                "oldest_age_days": None,
                "over_30_days": 0,
            },
        )
        entry["orders"] = int(str(entry["orders"])) + 1
        oldest = entry["oldest_age_days"]
        entry["oldest_age_days"] = age if oldest is None else max(int(str(oldest)), age)
        if age > 30:
            entry["over_30_days"] = int(str(entry["over_30_days"])) + 1
            attention += 1
        elif row["priority"] == "critical" and age > 7:
            attention += 1
    priorities = [stats[name] for name in order if name in stats]
    return {
        "as_of": day.isoformat(),
        "priorities": priorities,
        "open_orders": len(rows),
        "attention": attention,
    }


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
    bounds = (oc.stamp(start), oc.stamp(start), oc.stamp(end), oc.stamp(end))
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
    return {
        "from_on": oc.stamp(start),
        "to_on": oc.stamp(end),
        "vehicles": vehicles,
        "attention": attention,
    }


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
    return {
        "as_of": day.isoformat(),
        "within_days": horizon,
        "entries": entries,
        "attention": attention,
    }
