"""Facility summary: per-facility attention picture plus totals.

Spend detail lives in ``facility_spend_report``; the summary
folds its by-facility totals into the attention rows.
"""

from __future__ import annotations

from ridgeward import (
    building_services,
    facilities,
    facility_inspections,
    facility_spend_report,
    records,
    timeutil,
)
from ridgeward import vocab_facilities as vocab


def facility_summary(
    conn: records.Connection, *, as_of: str | None = None, from_on: str | None = None,
    to_on: str | None = None
) -> dict[str, object]:
    """Per-facility attention picture plus totals; exit 1 via handler."""
    when = facilities.parse_day(as_of, "as_of")
    spend = facility_spend_report.spend_report(conn, from_on=from_on, to_on=to_on, as_of=as_of)
    spend_by_code = {
        str(row["facility_code"]): int(str(row["total_cents"]))
        for row in records.dict_list(spend["by_facility"], "spend by_facility")
    }
    overdue_service_counts = _count_by_facility(
        building_services.overdue_services(conn, as_of=as_of)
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
