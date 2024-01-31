"""Lodge housekeeping report.

lodge_reports covers occupancy and revenue; this module
reports the housekeeping load behind the rooms."""

from __future__ import annotations

import sqlite3

from ridgeward import dining_common as dc
from ridgeward import timeutil
from ridgeward.ticketing_common import num
from ridgeward.vocab_lodge import HOUSEKEEPING_KINDS


def housekeeping(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
    as_of: str | None = None,
) -> dict[str, object]:
    """Housekeeping load by kind over a due-date window.

    Averages use actual minutes where recorded and fall back
    to estimates nowhere: a task without actuals contributes
    to counts but not to the average, so the figure never
    invents work. Overdue and inspection-waiting tasks are
    attention, because both block a room earning ``ready``.
    """
    start, end = dc.window_bounds(from_on, to_on)
    day = timeutil.format_date(dc.as_of_date(as_of))
    rows: list[dict[str, object]] = []
    for row in conn.execute(
        "SELECT kind, COUNT(*) AS tasks, "
        "COALESCE(SUM(CASE WHEN status IN ('pending', 'in_progress') THEN 1 ELSE 0 END), 0) "
        "AS open_tasks, "
        "COALESCE(SUM(CASE WHEN status = 'cleaned' THEN 1 ELSE 0 END), 0) AS awaiting, "
        "COALESCE(SUM(CASE WHEN status = 'inspected' THEN 1 ELSE 0 END), 0) AS inspected, "
        "COALESCE(SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END), 0) AS cancelled, "
        "COALESCE(SUM(inspection_attempts), 0) AS inspection_attempts, "
        "COALESCE(SUM(estimated_minutes), 0) AS estimated_minutes, "
        "COALESCE(SUM(actual_minutes), 0) AS actual_minutes, "
        "COALESCE(SUM(CASE WHEN actual_minutes IS NOT NULL THEN 1 ELSE 0 END), 0) "
        "AS timed_tasks, "
        "COALESCE(SUM(CASE WHEN due_on < ? AND status IN "
        "('pending', 'in_progress', 'cleaned') THEN 1 ELSE 0 END), 0) AS overdue "
        "FROM lodge_housekeeping_tasks "
        "WHERE (? IS NULL OR due_on >= ?) AND (? IS NULL OR due_on <= ?) "
        "GROUP BY kind ORDER BY kind",
        (day, start, start, end, end),
    ).fetchall():
        timed = int(row["timed_tasks"])
        rows.append(
            {
                "kind": str(row["kind"]),
                "tasks": int(row["tasks"]),
                "open_tasks": int(row["open_tasks"]),
                "awaiting_inspection": int(row["awaiting"]),
                "inspected": int(row["inspected"]),
                "cancelled": int(row["cancelled"]),
                "inspection_attempts": int(row["inspection_attempts"]),
                "estimated_minutes": int(row["estimated_minutes"]),
                "actual_minutes": int(row["actual_minutes"]),
                "timed_tasks": timed,
                "avg_actual_minutes_x10": (
                    dc.ratio_round(int(row["actual_minutes"]) * 10, timed) if timed else None
                ),
                "overdue": int(row["overdue"]),
            }
        )
    by_kind = {str(row["kind"]): row for row in rows}
    for kind in HOUSEKEEPING_KINDS:
        by_kind.setdefault(
            kind,
            {
                "kind": kind,
                "tasks": 0,
                "open_tasks": 0,
                "awaiting_inspection": 0,
                "inspected": 0,
                "cancelled": 0,
                "inspection_attempts": 0,
                "estimated_minutes": 0,
                "actual_minutes": 0,
                "timed_tasks": 0,
                "avg_actual_minutes_x10": None,
                "overdue": 0,
            },
        )
    ordered = [by_kind[kind] for kind in HOUSEKEEPING_KINDS]
    overdue_total = sum(num(row, "overdue") for row in ordered)
    awaiting_total = sum(num(row, "awaiting_inspection") for row in ordered)
    return {
        "from_on": start,
        "to_on": end,
        "as_of": day,
        "rows": ordered,
        "tasks_total": sum(num(row, "tasks") for row in ordered),
        "inspected_total": sum(num(row, "inspected") for row in ordered),
        "overdue_total": overdue_total,
        "awaiting_inspection": awaiting_total,
        "rooms_dirty": int(
            conn.execute("SELECT COUNT(*) AS n FROM lodge_rooms WHERE status = 'dirty'").fetchone()[
                "n"
            ]
        ),
        "rooms_ready": int(
            conn.execute("SELECT COUNT(*) AS n FROM lodge_rooms WHERE status = 'ready'").fetchone()[
                "n"
            ]
        ),
        "attention": overdue_total + awaiting_total,
    }
