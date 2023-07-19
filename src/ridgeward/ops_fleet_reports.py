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
