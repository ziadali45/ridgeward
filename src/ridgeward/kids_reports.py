"""Kids club reports: day summary, attendance, ratio, revenue.

Every figure is an exact integer -- cents, children, carers,
minutes -- from batch aggregate queries, never a per-row lookup.
Revenue is stated gross, discount, total, fee, refund, late
fees, and net so a cancelled sibling reconciles to the cent.

Problem reports answer negative: a summary with unnotified or
serious incidents or an open room without a lead, an attendance
window with late pickups or children still present, a ratio
window with a breached room, and a revenue window that refunded
anything all exit 1.
"""

from __future__ import annotations

import sqlite3

from ridgeward.kids_common import day_summary, num, ratio_round, status_counts, window
from ridgeward.vocab_kids import ENROLMENT_STATUSES


def _day_enrolment_sum(expr: str, condition: str = "") -> str:
    """One enrolment aggregate over sessions on the day.

    The expression and condition are literal fragments from the
    summary definition below, never user input.
    """
    return (
        f"(SELECT COALESCE(SUM({expr}), 0) FROM kids_enrolments e, d "
        f"WHERE e.session_date = d.day{condition})"
    )


_SUMMARY_SQL = (
    "WITH d AS (SELECT ? AS day) SELECT "
    "(SELECT COUNT(*) FROM kids_rooms WHERE status = 'open') AS rooms_open, "
    "(SELECT COUNT(*) FROM kids_rooms WHERE status = 'closed') AS rooms_closed, "
    "(SELECT COUNT(*) FROM kids_rooms WHERE status = 'maintenance') AS rooms_maintenance, "
    "(SELECT COUNT(*) FROM kids_programmes WHERE status = 'active') AS programmes_active, "
    "(SELECT COUNT(*) FROM kids_enrolments, d WHERE session_date = d.day) "
    "AS enrolments_on_day, "
    "(SELECT COUNT(*) FROM kids_enrolments, d WHERE session_date = d.day "
    "AND status = 'enrolled') AS enrolled_on_day, "
    "(SELECT COUNT(*) FROM kids_attendance a JOIN kids_enrolments e "
    "ON e.id = a.enrolment_id, d WHERE e.session_date = d.day "
    "AND a.status = 'present') AS present_on_day, "
    "(SELECT COUNT(*) FROM kids_attendance a JOIN kids_enrolments e "
    "ON e.id = a.enrolment_id, d WHERE e.session_date = d.day "
    "AND a.status = 'checked_out') AS checked_out_on_day, "
    "(SELECT COUNT(*) FROM kids_enrolments e, d WHERE e.session_date = d.day "
    "AND e.status = 'enrolled' AND NOT EXISTS "
    "(SELECT 1 FROM kids_attendance a WHERE a.enrolment_id = e.id)) AS not_arrived_on_day, "
    "(SELECT COUNT(*) FROM kids_carers, d WHERE duty_date = d.day "
    "AND status = 'present') AS carers_present_on_day, "
    "(SELECT COUNT(*) FROM kids_carers, d WHERE duty_date = d.day "
    "AND status = 'present' AND role = 'lead') AS leads_present_on_day, "
    "(SELECT COUNT(*) FROM kids_rooms r, d WHERE r.status = 'open' AND NOT EXISTS "
    "(SELECT 1 FROM kids_carers c WHERE c.room_id = r.id AND c.duty_date = d.day "
    "AND c.status = 'present' AND c.role = 'lead')) AS open_rooms_without_lead, "
    + _day_enrolment_sum("e.price_cents")
    + " AS gross_cents_on_day, "
    + _day_enrolment_sum("e.discount_cents")
    + " AS discount_cents_on_day, "
    + _day_enrolment_sum("e.total_cents - e.refund_cents")
    + " AS net_revenue_cents_on_day, "
    + _day_enrolment_sum("e.refund_cents")
    + " AS refund_cents_on_day, "
    "(SELECT COALESCE(SUM(a.late_fee_cents), 0) FROM kids_attendance a "
    "JOIN kids_enrolments e ON e.id = a.enrolment_id, d "
    "WHERE e.session_date = d.day) AS late_fee_cents_on_day, "
    "(SELECT COUNT(*) FROM kids_incidents, d WHERE date(occurred_at) = d.day) "
    "AS incidents_on_day, "
    "(SELECT COUNT(*) FROM kids_incidents, d WHERE date(occurred_at) = d.day "
    "AND severity IN ('serious', 'critical')) AS serious_incidents_on_day, "
    "(SELECT COUNT(*) FROM kids_incidents, d WHERE date(occurred_at) = d.day "
    "AND parent_notified = 0) AS unnotified_incidents_on_day"
)
_SUMMARY_FIELDS_TEXT = (
    "rooms_open rooms_closed rooms_maintenance programmes_active "
    "enrolments_on_day enrolled_on_day present_on_day checked_out_on_day "
    "not_arrived_on_day carers_present_on_day leads_present_on_day "
    "open_rooms_without_lead gross_cents_on_day discount_cents_on_day "
    "net_revenue_cents_on_day refund_cents_on_day late_fee_cents_on_day "
    "incidents_on_day serious_incidents_on_day unnotified_incidents_on_day"
)


def summary(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    report, day_text = day_summary(conn, as_of, _SUMMARY_SQL, _SUMMARY_FIELDS_TEXT)
    report["enrolments_by_status_on_day"] = status_counts(
        conn,
        "SELECT status, COUNT(*) AS n FROM kids_enrolments WHERE session_date = ? GROUP BY status",
        day_text,
        ENROLMENT_STATUSES,
    )
    enrolled = num(report, "enrolled_on_day")
    arrived = num(report, "present_on_day") + num(report, "checked_out_on_day")
    report["arrival_pct_x10_on_day"] = ratio_round(arrived * 1_000, enrolled) if enrolled else 0
    report["attention"] = (
        num(report, "unnotified_incidents_on_day")
        + num(report, "serious_incidents_on_day")
        + num(report, "open_rooms_without_lead")
    )
    return report


_ATTENDANCE_FIELDS_TEXT = (
    "enrolments enrolled cancelled checked_in present checked_out absent "
    "minutes_present late_pickups late_minutes late_blocks late_fee_cents"
)
_ATTENDANCE_FIELDS: tuple[str, ...] = tuple(_ATTENDANCE_FIELDS_TEXT.split())


def attendance(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Per-day attendance: arrivals, collections, lateness exact."""
    start, end = window(from_on, to_on)
    rows = conn.execute(
        "SELECT e.session_date AS day, COUNT(*) AS enrolments, "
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
    report_rows: list[dict[str, object]] = []
    totals: dict[str, int] = dict.fromkeys(_ATTENDANCE_FIELDS, 0)
    for row in rows:
        entry: dict[str, object] = {"day": str(row["day"])}
        for field in _ATTENDANCE_FIELDS:
            entry[field] = int(row[field])
            totals[field] += int(row[field])
        checked = int(row["checked_out"])
        entry["mean_minutes_present"] = (
            ratio_round(int(row["minutes_present"]), checked) if checked else 0
        )
        report_rows.append(entry)
    return {
        "from_on": start,
        "to_on": end,
        "rows": report_rows,
        "days": len(report_rows),
        "totals": totals,
        "attention": totals["late_pickups"] + totals["present"],
    }
