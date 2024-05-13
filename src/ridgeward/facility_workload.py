"""Contractor workload report and the facility spend window.

Split from ``facility_reports``: open load and window spend per
contractor, idle ones included, over the same spend window the
spend report uses. Summary and spend stay in ``facility_reports``.
"""

from __future__ import annotations

from datetime import date

from ridgeward import facilities, records, timeutil


def spend_window(from_on: str | None, to_on: str | None, as_of: date) -> tuple[date, date]:
    start, end = facilities.window(from_on, to_on)
    return start or date(as_of.year, 1, 1), end or as_of


def contractor_workload(
    conn: records.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
    as_of: str | None = None,
) -> list[dict[str, object]]:
    """Open load and window spend per contractor, idle ones included."""
    when = facilities.parse_day(as_of, "as_of")
    start, end = spend_window(from_on, to_on, when)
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
