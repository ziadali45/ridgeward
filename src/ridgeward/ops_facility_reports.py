"""Facility, asset, and procurement analytics.

Backlog value, estimate accuracy, inspection horizons, warranty
exposure, and vendor scorecards -- exact cents and days throughout,
derived from the registers the domain commands maintain.
"""

from __future__ import annotations

import calendar
import sqlite3
from datetime import date

from ridgeward import ops_analytics_common as oc

_OPEN_WORK = "status IN ('open', 'in_progress', 'blocked')"


def facility_backlog_value(
    conn: sqlite3.Connection, *, as_of: str | None = None
) -> dict[str, object]:
    """Open facility work valued by priority, with blockage named.

    The backlog is money and risk, not just a count: estimated
    cents, blocked orders, overdue orders, and orders nobody owns
    (no member, no contractor) split by priority. ``attention``
    counts overdue urgent work plus every blocked order.
    """
    day = oc.as_of_day(as_of)
    rows = conn.execute(
        "SELECT priority, COUNT(*) AS orders, "
        "COALESCE(SUM(estimated_cost_cents), 0) AS estimated_cents, "
        "SUM(status = 'blocked') AS blocked, "
        "SUM(due_on < ?) AS overdue, "
        "SUM(assigned_member_id IS NULL AND contractor_id IS NULL) AS unassigned "
        f"FROM work_orders WHERE {_OPEN_WORK} GROUP BY priority",
        (day.isoformat(),),
    ).fetchall()
    order = ("urgent", "high", "normal", "low")
    found = {str(row["priority"]): row for row in rows}
    priorities: list[dict[str, object]] = []
    attention = 0
    for name in order:
        row = found.get(name)
        entry = {
            "priority": name,
            "orders": int(row["orders"]) if row else 0,
            "estimated_cents": int(row["estimated_cents"]) if row else 0,
            "blocked": int(row["blocked"]) if row else 0,
            "overdue": int(row["overdue"]) if row else 0,
            "unassigned": int(row["unassigned"]) if row else 0,
        }
        attention += int(str(entry["blocked"]))
        if name == "urgent":
            attention += int(str(entry["overdue"]))
        priorities.append(entry)
    return {
        "as_of": day.isoformat(),
        "priorities": priorities,
        "open_orders": sum(int(str(p["orders"])) for p in priorities),
        "estimated_cents": sum(int(str(p["estimated_cents"])) for p in priorities),
        "attention": attention,
    }


def facility_cost_variance(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Estimate accuracy on completed work, by category.

    Signed variance in cents and percent shows whether a category
    systematically under-estimates. ``attention`` counts categories
    landing more than a fifth over estimate -- the budgeting leak.
    """
    start, end = oc.window(from_on, to_on)
    bounds = (oc.stamp(start), oc.stamp(start), oc.stamp(end), oc.stamp(end))
    rows = conn.execute(
        "SELECT category, COUNT(*) AS orders, "
        "COALESCE(SUM(estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(actual_cost_cents), 0) AS actual_cents "
        "FROM work_orders WHERE status = 'done' AND completed_on IS NOT NULL "
        "AND (? IS NULL OR completed_on >= ?) AND (? IS NULL OR completed_on <= ?) "
        "GROUP BY category ORDER BY category",
        bounds,
    ).fetchall()
    categories: list[dict[str, object]] = []
    attention = 0
    for row in rows:
        estimated, actual = int(row["estimated_cents"]), int(row["actual_cents"])
        variance = oc.pct_x100(actual - estimated, estimated)
        flagged = variance is not None and variance > 2000
        attention += 1 if flagged else 0
        categories.append(
            {
                "category": str(row["category"]),
                "orders": int(row["orders"]),
                "estimated_cents": estimated,
                "actual_cents": actual,
                "variance_cents": actual - estimated,
                "variance_pct_x100": variance,
                "needs_attention": flagged,
            }
        )
    return {
        "from_on": oc.stamp(start),
        "to_on": oc.stamp(end),
        "categories": categories,
        "attention": attention,
    }
