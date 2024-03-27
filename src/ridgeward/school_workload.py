"""School instructor workload and overdue reports.

Workload states each instructor's booked teaching against the
window; overdue lists enrolments and rentals past their stated
dates. Summary and revenue stay in school_reports."""

from __future__ import annotations

from ridgeward import records, school_common, timeutil
from ridgeward.school_reports import _range_bounds


def workload(
    conn: records.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    """Per-instructor sessions, minutes, students, and gross in a window."""
    start, end = _range_bounds(from_on, to_on)
    rows = conn.execute(
        "SELECT i.code AS instructor_code, m.name AS instructor_name, "
        "i.cert_level AS cert_level, i.status AS status, "
        "COUNT(b.id) AS bookings, "
        "COALESCE(SUM(b.students_count), 0) AS students, "
        "COALESCE(SUM(b.status IN ('booked', 'confirmed')), 0) AS live, "
        "COALESCE(SUM(b.status = 'completed'), 0) AS completed, "
        "COALESCE(SUM(b.status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(b.status = 'no_show'), 0) AS no_shows, "
        "COALESCE(SUM(CASE WHEN b.status != 'cancelled' "
        "THEN b.total_cents END), 0) AS gross_cents, "
        "COALESCE(s.sessions, 0) AS sessions, "
        "COALESCE(s.minutes, 0) AS minutes "
        "FROM school_instructors i JOIN members m ON m.id = i.member_id "
        "LEFT JOIN lesson_bookings b ON b.instructor_id = i.id "
        "AND (? IS NULL OR b.starts_at >= ?) AND (? IS NULL OR b.starts_at < ?) "
        "LEFT JOIN (SELECT instructor_id, COUNT(*) AS sessions, "
        "SUM(duration_minutes) AS minutes FROM ("
        "SELECT DISTINCT b2.instructor_id, b2.starts_at, p.duration_minutes "
        "FROM lesson_bookings b2 JOIN lesson_products p ON p.id = b2.product_id "
        "WHERE b2.status IN ('booked', 'confirmed', 'completed') "
        "AND (? IS NULL OR b2.starts_at >= ?) "
        "AND (? IS NULL OR b2.starts_at < ?)) GROUP BY instructor_id) s "
        "ON s.instructor_id = i.id "
        "GROUP BY i.id ORDER BY minutes DESC, i.code",
        (start,) * 2 + (end,) * 2 + (start,) * 2 + (end,) * 2,
    ).fetchall()
    fields = (
        "instructor_code",
        "instructor_name",
        "cert_level",
        "status",
        "bookings",
        "students",
        "live",
        "completed",
        "cancelled",
        "no_shows",
        "gross_cents",
        "sessions",
        "minutes",
    )
    return [records.row_dict(row, fields) for row in rows]


def overdue(conn: records.Connection, *, as_of: str | None = None) -> list[dict[str, object]]:
    """Rentals still out past their due time, with accrued charge."""
    moment = school_common.moment(as_of, "as_of")
    rows = conn.execute(
        "SELECT r.code, r.customer_name, r.out_at, r.due_at, "
        "r.daily_rate_cents, r.damage_cents, i.code AS item_code, "
        "i.kind AS item_kind, i.size AS item_size, b.code AS booking_code "
        "FROM rentals r JOIN rental_items i ON i.id = r.item_id "
        "LEFT JOIN lesson_bookings b ON b.id = r.booking_id "
        "WHERE r.status = 'out' AND r.due_at < ? ORDER BY r.due_at, r.code",
        (timeutil.format_datetime(moment),),
    ).fetchall()
    fields = (
        "code",
        "customer_name",
        "out_at",
        "due_at",
        "daily_rate_cents",
        "damage_cents",
        "item_code",
        "item_kind",
        "item_size",
        "booking_code",
    )
    result: list[dict[str, object]] = []
    for row in rows:
        rental = records.row_dict(row, fields)
        out = timeutil.parse_stored_datetime(str(rental["out_at"]))
        due = timeutil.parse_stored_datetime(str(rental["due_at"]))
        periods = school_common.rental_periods(out, moment)
        rental["overdue_minutes"] = int((moment - due).total_seconds()) // 60
        rental["periods_so_far"] = periods
        rental["accrued_cents"] = periods * int(str(rental["daily_rate_cents"])) + int(
            str(rental["damage_cents"])
        )
        result.append(rental)
    return result
