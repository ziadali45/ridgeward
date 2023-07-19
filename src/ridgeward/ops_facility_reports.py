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


def facility_inspection_forecast(
    conn: sqlite3.Connection, *, as_of: str | None = None, within_days: int | None = None
) -> dict[str, object]:
    """Latest inspection per facility and kind, forecast by horizon.

    A facility with no inspection at all is one ``never`` entry, so
    absence cannot masquerade as compliance; kinds a facility has
    been inspected for forecast from their latest due date.
    ``attention`` counts overdue, never, and latest-failed entries.
    """
    day = oc.as_of_day(as_of)
    horizon = oc.bounded(within_days, "within_days", default=90, minimum=0, maximum=730)
    facilities = conn.execute("SELECT id, code FROM facilities ORDER BY code").fetchall()
    entries: list[dict[str, object]] = []
    attention = 0
    for facility in facilities:
        kinds = conn.execute(
            "SELECT DISTINCT kind FROM facility_inspections WHERE facility_id = ? ORDER BY kind",
            (int(facility["id"]),),
        ).fetchall()
        if not kinds:
            entries.append(
                {
                    "facility_code": str(facility["code"]),
                    "kind": "all",
                    "state": "never",
                    "next_due_on": None,
                    "days_until_due": None,
                    "last_result": None,
                    "findings_count": None,
                }
            )
            attention += 1
            continue
        for kind_row in kinds:
            kind = str(kind_row["kind"])
            latest = conn.execute(
                "SELECT result, next_due_on, findings_count FROM facility_inspections "
                "WHERE facility_id = ? AND kind = ? ORDER BY on_date DESC, id DESC LIMIT 1",
                (int(facility["id"]), kind),
            ).fetchone()
            due = date.fromisoformat(str(latest["next_due_on"]))
            days = (due - day).days
            if days > horizon:
                continue
            state = (
                "overdue"
                if days < 0
                else "due_7"
                if days <= 7
                else "due_30"
                if days <= 30
                else "due_90"
            )
            if state == "overdue" or latest["result"] == "fail":
                attention += 1
            entries.append(
                {
                    "facility_code": str(facility["code"]),
                    "kind": kind,
                    "state": state,
                    "next_due_on": due.isoformat(),
                    "days_until_due": days,
                    "last_result": str(latest["result"]),
                    "findings_count": int(latest["findings_count"]),
                }
            )
    entries.sort(
        key=lambda e: (
            e["days_until_due"] is None,
            int(str(e["days_until_due"])) if e["days_until_due"] is not None else 0,
            str(e["facility_code"]),
            str(e["kind"]),
        )
    )
    return {
        "as_of": day.isoformat(),
        "within_days": horizon,
        "entries": entries,
        "attention": attention,
    }


def _add_months(day: date, months: int) -> date:
    """Calendar months on, clamping to the target month's last day."""
    total = day.year * 12 + (day.month - 1) + months
    year, month = divmod(total, 12)
    last = calendar.monthrange(year, month + 1)[1]
    return date(year, month + 1, min(day.day, last))


def asset_warranty_horizon(
    conn: sqlite3.Connection, *, as_of: str | None = None, within_days: int | None = None
) -> dict[str, object]:
    """Warranty expiry forecast with purchase value at risk.

    Warranty ends ``warranty_months`` calendar months after
    acquisition (month-end clamped). In-service and quarantined
    assets expiring inside the horizon -- or already expired --
    carry their purchase cost as value at risk; ``attention``
    counts the already-expired.
    """
    day = oc.as_of_day(as_of)
    horizon = oc.bounded(within_days, "within_days", default=180, minimum=0, maximum=1825)
    rows = conn.execute(
        "SELECT code, name, status, acquired_on, warranty_months, purchase_cost_cents "
        "FROM assets WHERE status IN ('in_service', 'quarantined') "
        "AND warranty_months > 0 ORDER BY code"
    ).fetchall()
    assets: list[dict[str, object]] = []
    attention = 0
    for row in rows:
        ends = _add_months(date.fromisoformat(str(row["acquired_on"])), int(row["warranty_months"]))
        days = (ends - day).days
        if days > horizon:
            continue
        state = "expired" if days < 0 else "due_30" if days <= 30 else "due_horizon"
        attention += 1 if state == "expired" else 0
        assets.append(
            {
                "asset_code": str(row["code"]),
                "name": str(row["name"]),
                "status": str(row["status"]),
                "warranty_ends_on": ends.isoformat(),
                "days_until_expiry": days,
                "state": state,
                "purchase_cost_cents": int(row["purchase_cost_cents"]),
            }
        )
    assets.sort(key=lambda a: (int(str(a["days_until_expiry"])), str(a["asset_code"])))
    return {
        "as_of": day.isoformat(),
        "within_days": horizon,
        "assets": assets,
        "value_at_risk_cents": sum(int(str(a["purchase_cost_cents"])) for a in assets),
        "attention": attention,
    }


def procurement_vendor_scorecard(
    conn: sqlite3.Connection, *, as_of: str | None = None
) -> dict[str, object]:
    """Per-vendor promised lead time, fill rate, and overdue orders.

    Promised lead is expected minus ordered days over live orders;
    fill rate is received over ordered units on sent orders. An
    order past its expected date with units outstanding is overdue,
    and ``attention`` counts those orders across vendors.
    """
    day = oc.as_of_day(as_of)
    rows = conn.execute(
        "SELECT o.vendor AS vendor, COUNT(DISTINCT o.id) AS orders, "
        "SUM(CAST(julianday(o.expected_on) - julianday(o.ordered_on) AS INTEGER)) "
        "AS promised_lead_days, "
        "COALESCE(SUM(l.quantity), 0) AS ordered_units, "
        "COALESCE(SUM(l.received_quantity), 0) AS received_units, "
        "COALESCE(SUM(l.quantity * l.unit_cost_cents), 0) AS ordered_cents "
        "FROM purchase_orders o LEFT JOIN purchase_order_lines l ON l.order_id = o.id "
        "WHERE o.status NOT IN ('cancelled', 'draft') GROUP BY o.vendor ORDER BY o.vendor"
    ).fetchall()
    overdue_rows = conn.execute(
        "SELECT o.vendor AS vendor, COUNT(*) AS overdue_orders, "
        "MAX(CAST(julianday(?) - julianday(o.expected_on) AS INTEGER)) AS max_days_late "
        "FROM purchase_orders o WHERE o.status IN ('sent', 'partially_received') "
        "AND o.expected_on < ? AND EXISTS (SELECT 1 FROM purchase_order_lines l "
        "WHERE l.order_id = o.id AND l.received_quantity < l.quantity) "
        "GROUP BY o.vendor",
        (day.isoformat(), day.isoformat()),
    ).fetchall()
    overdue = {str(row["vendor"]): row for row in overdue_rows}
    vendors: list[dict[str, object]] = []
    attention = 0
    for row in rows:
        vendor = str(row["vendor"])
        late = overdue.get(vendor)
        overdue_orders = int(late["overdue_orders"]) if late else 0
        attention += overdue_orders
        vendors.append(
            {
                "vendor": vendor,
                "orders": int(row["orders"]),
                "avg_promised_lead_days_x100": oc.scaled_x100(
                    int(row["promised_lead_days"] or 0), int(row["orders"])
                ),
                "ordered_units": int(row["ordered_units"]),
                "received_units": int(row["received_units"]),
                "fill_rate_pct_x100": oc.pct_x100(
                    int(row["received_units"]), int(row["ordered_units"])
                ),
                "ordered_cents": int(row["ordered_cents"]),
                "overdue_orders": overdue_orders,
                "max_days_late": int(late["max_days_late"]) if late else None,
            }
        )
    return {"as_of": day.isoformat(), "vendors": vendors, "attention": attention}
