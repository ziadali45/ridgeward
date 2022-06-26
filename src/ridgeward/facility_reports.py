"""Facility reports: summary attention, spend, contractor workload.

Spend is exact cents from two sources inside a window: completed work
orders (actual cost, by completion date) and system services (cost,
by service date). Aggregation happens in SQL grouped queries, never
per-row loops, so the reports stay flat as the register grows.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import (
    building_systems,
    facilities,
    facility_inspections,
    records,
    timeutil,
    work_orders,
)
from ridgeward import vocab_facilities as vocab


def _spend_window(from_on: str | None, to_on: str | None, as_of: date) -> tuple[date, date]:
    start, end = facilities.window(from_on, to_on)
    return start or date(as_of.year, 1, 1), end or as_of


def _grouped_cents(
    conn: sqlite3.Connection, sql: str, values: tuple[object, ...]
) -> dict[str, int]:
    return {str(row["label"]): int(row["cents"]) for row in conn.execute(sql, values)}


def spend_report(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
    as_of: str | None = None,
) -> dict[str, object]:
    """Window spend by category and by facility, exact cents."""
    when = facilities.parse_day(as_of, "as_of")
    start, end = _spend_window(from_on, to_on, when)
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


def contractor_workload(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
    as_of: str | None = None,
) -> list[dict[str, object]]:
    """Open load and window spend per contractor, idle ones included."""
    when = facilities.parse_day(as_of, "as_of")
    start, end = _spend_window(from_on, to_on, when)
    rows = conn.execute(
        "SELECT c.code, c.name, c.trade, c.status, c.insurance_expires_on, "
        "SUM(CASE WHEN w.status IN ('open', 'in_progress', 'blocked') THEN 1 ELSE 0 END) "
        "  AS open_count, "
        "SUM(CASE WHEN w.status = 'blocked' THEN 1 ELSE 0 END) AS blocked_count, "
        "SUM(CASE WHEN w.status IN ('open', 'in_progress', 'blocked') "
        "  AND w.due_on < ? THEN 1 ELSE 0 END) AS overdue_count, "
        "SUM(CASE WHEN w.status IN ('open', 'in_progress', 'blocked') "
        "  THEN w.estimated_cost_cents ELSE 0 END) AS open_estimated_cents, "
        "SUM(CASE WHEN w.status = 'done' AND w.completed_on BETWEEN ? AND ? "
        "  THEN w.actual_cost_cents ELSE 0 END) AS completed_cents, "
        "SUM(CASE WHEN w.status = 'done' AND w.completed_on BETWEEN ? AND ? "
        "  THEN 1 ELSE 0 END) AS completed_count "
        "FROM contractors c LEFT JOIN work_orders w ON w.contractor_id = c.id "
        "GROUP BY c.id ORDER BY c.code",
        (
            timeutil.format_date(when),
            timeutil.format_date(start),
            timeutil.format_date(end),
            timeutil.format_date(start),
            timeutil.format_date(end),
        ),
    ).fetchall()
    workload: list[dict[str, object]] = []
    for row in rows:
        expires = timeutil.parse_stored_date(str(row["insurance_expires_on"]))
        workload.append(
            {
                "contractor_code": row["code"],
                "name": row["name"],
                "trade": row["trade"],
                "status": row["status"],
                "insurance_expires_on": row["insurance_expires_on"],
                "insurance_expired": expires < when,
                "open_count": int(row["open_count"] or 0),
                "blocked_count": int(row["blocked_count"] or 0),
                "overdue_count": int(row["overdue_count"] or 0),
                "open_estimated_cents": int(row["open_estimated_cents"] or 0),
                "completed_count": int(row["completed_count"] or 0),
                "completed_cents": int(row["completed_cents"] or 0),
                "from_on": timeutil.format_date(start),
                "to_on": timeutil.format_date(end),
            }
        )
    return workload


def facility_summary(
    conn: sqlite3.Connection,
    *,
    as_of: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Per-facility attention picture plus totals; exit 1 via handler."""
    when = facilities.parse_day(as_of, "as_of")
    spend = spend_report(conn, from_on=from_on, to_on=to_on, as_of=as_of)
    spend_by_code = {
        str(row["facility_code"]): int(str(row["total_cents"]))
        for row in _dict_rows(spend["by_facility"])
    }
    overdue_service_counts = _count_by_facility(
        building_systems.overdue_services(conn, as_of=as_of)
    )
    overdue_inspection_counts = _count_by_facility(
        facility_inspections.overdue_inspections(conn, as_of=as_of)
    )
    priority_rows = conn.execute(
        "SELECT f.code AS facility_code, w.priority, COUNT(*) AS n, "
        "SUM(CASE WHEN w.due_on < ? THEN 1 ELSE 0 END) AS overdue_n, "
        "SUM(CASE WHEN w.status = 'blocked' THEN 1 ELSE 0 END) AS blocked_n "
        "FROM work_orders w JOIN facilities f ON f.id = w.facility_id "
        "WHERE w.status IN ('open', 'in_progress', 'blocked') "
        "GROUP BY f.code, w.priority",
        (timeutil.format_date(when),),
    ).fetchall()
    open_by_facility: dict[str, dict[str, int]] = {}
    overdue_work: dict[str, int] = {}
    blocked_work: dict[str, int] = {}
    for row in priority_rows:
        code = str(row["facility_code"])
        open_by_facility.setdefault(code, dict.fromkeys(vocab.WORK_PRIORITIES, 0))
        open_by_facility[code][str(row["priority"])] = int(row["n"])
        overdue_work[code] = overdue_work.get(code, 0) + int(row["overdue_n"] or 0)
        blocked_work[code] = blocked_work.get(code, 0) + int(row["blocked_n"] or 0)
    summaries: list[dict[str, object]] = []
    for facility in facilities.list_facilities(conn):
        code = str(facility["code"])
        attention = (
            overdue_service_counts.get(code, 0)
            + overdue_inspection_counts.get(code, 0)
            + overdue_work.get(code, 0)
            + (0 if facility["status"] == "open" else 1)
        )
        summaries.append(
            {
                "facility_code": code,
                "name": facility["name"],
                "kind": facility["kind"],
                "status": facility["status"],
                "open_work_by_priority": open_by_facility.get(
                    code, dict.fromkeys(vocab.WORK_PRIORITIES, 0)
                ),
                "open_work_count": sum(open_by_facility.get(code, {}).values()),
                "overdue_work_count": overdue_work.get(code, 0),
                "blocked_work_count": blocked_work.get(code, 0),
                "overdue_service_count": overdue_service_counts.get(code, 0),
                "overdue_inspection_count": overdue_inspection_counts.get(code, 0),
                "spend_cents": spend_by_code.get(code, 0),
                "attention_count": attention,
            }
        )
    critical_kinds = ",".join("?" for _ in vocab.CRITICAL_SYSTEM_KINDS)
    risk_row = conn.execute(
        "SELECT "
        f"(SELECT COUNT(*) FROM building_systems WHERE status = 'out_of_service' "
        f"  AND kind IN ({critical_kinds})) AS critical_out, "
        "(SELECT COUNT(*) FROM contractors WHERE status = 'active' "
        "  AND insurance_expires_on < ?) AS insurance_expired, "
        "(SELECT COUNT(*) FROM contractors WHERE status = 'active' "
        "  AND insurance_expires_on BETWEEN ? AND date(?, '+30 days')) AS insurance_expiring",
        (*vocab.CRITICAL_SYSTEM_KINDS, *(timeutil.format_date(when),) * 3),
    ).fetchone()
    totals = {
        "facilities": len(summaries),
        "open": sum(1 for row in summaries if row["status"] == "open"),
        "restricted": sum(1 for row in summaries if row["status"] == "restricted"),
        "closed": sum(1 for row in summaries if row["status"] == "closed"),
        "open_work_count": sum(int(str(row["open_work_count"])) for row in summaries),
        "overdue_work_count": sum(overdue_work.values()),
        "overdue_service_count": sum(overdue_service_counts.values()),
        "overdue_inspection_count": sum(overdue_inspection_counts.values()),
        "spend_cents": spend["total_cents"],
        "attention_count": sum(int(str(row["attention_count"])) for row in summaries),
        "critical_systems_out": int(risk_row["critical_out"]),
        "contractors_insurance_expired": int(risk_row["insurance_expired"]),
        "contractors_insurance_expiring_30d": int(risk_row["insurance_expiring"]),
    }
    return {
        "as_of": timeutil.format_date(when),
        "from_on": spend["from_on"],
        "to_on": spend["to_on"],
        "totals": totals,
        "facilities": summaries,
    }


def _count_by_facility(rows: list[dict[str, object]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        code = str(row["facility_code"])
        counts[code] = counts.get(code, 0) + 1
    return counts


def _dict_rows(value: object) -> list[dict[str, object]]:
    return records.dict_list(value, "spend by_facility")
