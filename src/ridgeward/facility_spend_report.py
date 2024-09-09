"""Facility spend report: exact cents inside a window.

Spend comes from two sources: completed work orders (actual
cost, by completion date) and system services (cost, by
service date). Aggregation happens in SQL grouped queries,
never per-row loops, so the report stays flat as the
register grows.
"""

from __future__ import annotations

from ridgeward import facilities, records, timeutil, work_orders
from ridgeward import vocab_facilities as vocab
from ridgeward.facility_workload import spend_window


def _grouped_cents(
    conn: records.Connection, sql: str, values: tuple[object, ...]
) -> dict[str, int]:
    return {str(row["label"]): int(row["cents"]) for row in conn.execute(sql, values)}


def spend_report(
    conn: records.Connection, *, from_on: str | None = None, to_on: str | None = None,
    as_of: str | None = None
) -> dict[str, object]:
    """Window spend by category and by facility, exact cents."""
    when = facilities.parse_day(as_of, "as_of")
    start, end = spend_window(from_on, to_on, when)
    bounds = (timeutil.format_date(start), timeutil.format_date(end))
    by_category = _grouped_cents(
        conn,
        "SELECT category AS label, SUM(actual_cost_cents) AS cents FROM work_orders "
        "WHERE status = 'done' AND completed_on BETWEEN ? AND ? GROUP BY category",
        bounds,
    )
    work_by_facility = _grouped_cents(
        conn,
        "SELECT f.code AS label, SUM(w.actual_cost_cents) AS cents FROM work_orders w "
        "JOIN facilities f ON f.id = w.facility_id "
        "WHERE w.status = 'done' AND w.completed_on BETWEEN ? AND ? GROUP BY f.code",
        bounds,
    )
    service_by_facility = _grouped_cents(
        conn,
        "SELECT f.code AS label, SUM(sv.cost_cents) AS cents FROM system_services sv "
        "JOIN building_systems s ON s.id = sv.system_id "
        "JOIN facilities f ON f.id = s.facility_id "
        "WHERE sv.on_date BETWEEN ? AND ? GROUP BY f.code",
        bounds,
    )
    facility_codes = sorted(set(work_by_facility) | set(service_by_facility))
    by_facility = [
        {
            "facility_code": code,
            "work_order_cents": work_by_facility.get(code, 0),
            "service_cents": service_by_facility.get(code, 0),
            "total_cents": work_by_facility.get(code, 0) + service_by_facility.get(code, 0),
        }
        for code in facility_codes
    ]
    work_total = sum(by_category.values())
    service_total = sum(service_by_facility.values())
    variance_row = conn.execute(
        "SELECT COUNT(*) AS done_count, "
        "COALESCE(SUM(estimated_cost_cents), 0) AS estimated_cents "
        "FROM work_orders WHERE status = 'done' AND completed_on BETWEEN ? AND ?",
        bounds,
    ).fetchone()
    estimated_total = int(variance_row["estimated_cents"])
    return {
        "from_on": bounds[0],
        "to_on": bounds[1],
        "work_order_cents": work_total,
        "service_cents": service_total,
        "total_cents": work_total + service_total,
        "completed_work_count": int(variance_row["done_count"]),
        "estimated_work_cents": estimated_total,
        "work_variance_cents": work_total - estimated_total,
        "work_variance_basis_points": work_orders.variance_basis_points(
            estimated_total, work_total
        ),
        "by_category": [
            {"category": category, "cents": by_category.get(category, 0)}
            for category in vocab.WORK_CATEGORIES
        ],
        "by_facility": by_facility,
    }
