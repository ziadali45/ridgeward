"""Kids club attendance report over a date window.

Every figure is an exact integer -- children, minutes, late
fees -- from one batch aggregate query, never a per-row lookup.
A window with late pickups or children still present answers
negative.
"""

from __future__ import annotations

import sqlite3

from ridgeward import dining_reports_common as drc
from ridgeward.dining_reports_common import dc
from ridgeward.kids_common import window
from ridgeward.records_core import field_tuple

_ATTENDANCE_FIELDS: tuple[str, ...] = field_tuple(
    "enrolments enrolled cancelled checked_in present checked_out absent "
    "minutes_present late_pickups late_minutes late_blocks late_fee_cents"
)


def attendance(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Per-day attendance: arrivals, collections, lateness exact."""
    start, end = window(from_on, to_on)
    rows = conn.execute(
        "SELECT e.session_date AS grp, COUNT(*) AS enrolments, "
        "COALESCE(SUM(CASE WHEN e.status = 'enrolled' THEN 1 ELSE 0 END), 0) AS enrolled, "
        "COALESCE(SUM(CASE WHEN e.status = 'cancelled' THEN 1 ELSE 0 END), 0) AS cancelled, "
        "COALESCE(SUM(CASE WHEN a.id IS NOT NULL THEN 1 ELSE 0 END), 0) AS checked_in, "
        "COALESCE(SUM(CASE WHEN a.status = 'present' THEN 1 ELSE 0 END), 0) AS present, "
        "COALESCE(SUM(CASE WHEN a.status = 'checked_out' THEN 1 ELSE 0 END), 0) "
        "AS checked_out, "
        "COALESCE(SUM(CASE WHEN e.status = 'enrolled' AND a.id IS NULL THEN 1 ELSE 0 END), 0) "
        "AS absent, "
        "COALESCE(SUM(a.minutes_present), 0) AS minutes_present, "
        "COALESCE(SUM(CASE WHEN a.late_blocks > 0 THEN 1 ELSE 0 END), 0) AS late_pickups, "
        "COALESCE(SUM(a.late_minutes), 0) AS late_minutes, "
        "COALESCE(SUM(a.late_blocks), 0) AS late_blocks, "
        "COALESCE(SUM(a.late_fee_cents), 0) AS late_fee_cents "
        "FROM kids_enrolments e LEFT JOIN kids_attendance a ON a.enrolment_id = e.id "
        "WHERE (? IS NULL OR e.session_date >= ?) AND (? IS NULL OR e.session_date <= ?) "
        "GROUP BY e.session_date ORDER BY e.session_date",
        (start, start, end, end),
    ).fetchall()
    report_rows, totals = drc.grouped_entries(rows, _ATTENDANCE_FIELDS, group_key="day")
    for entry in report_rows:
        checked = dc.num(entry, "checked_out")
        entry["mean_minutes_present"] = (
            dc.ratio_round(dc.num(entry, "minutes_present"), checked) if checked else 0
        )
    return {
        "from_on": start,
        "to_on": end,
        "rows": report_rows,
        "days": len(report_rows),
        "totals": totals,
        "attention": totals["late_pickups"] + totals["present"],
    }
