"""Facility warranty horizon and vendor scorecard reports.

Split from ``ops_facility_reports``: warranty expiry and
procurement vendor scoring read asset and contractor registers;
backlog, cost variance, and inspection forecast stay there."""

from __future__ import annotations

import calendar
import sqlite3
from datetime import date

from ridgeward import ops_analytics_common as oc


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
    return oc.dated(
        day,
        attention,
        within_days=horizon,
        assets=assets,
        value_at_risk_cents=sum(int(str(a["purchase_cost_cents"])) for a in assets),
    )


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
