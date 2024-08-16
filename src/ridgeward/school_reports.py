"""School and rental reports: summary, revenue, workload, overdue.

Every figure is exact integer cents or minutes. Revenue counts a
booking's snapshotted total while it stands (booked, confirmed,
completed, or no-show) and, once cancelled, only the fee kept; the
refund is reported alongside so the day reconciles. Instructor
minutes count a group session once however many bookings share it.
Problem reports (overdue rentals, a summary with overdue rentals)
answer negative so the CLI exits 1.
"""

from __future__ import annotations

from ridgeward import records, school_common, timeutil


def _day_bounds(on: str | None) -> tuple[str, str, str]:
    day = timeutil.parse_date(on, "on") if on else timeutil.today_utc()
    start = timeutil.format_date(day)
    end = school_common.day_end_text(day)
    return start, start, end


def summary(
    conn: records.Connection, *, on: str | None = None, as_of: str | None = None
) -> dict[str, object]:
    """One day at the school: bookings, teaching minutes, fleet state."""
    day, start, end = _day_bounds(on)
    as_of_moment = school_common.moment(as_of, "as_of")
    as_of_text = timeutil.format_datetime(as_of_moment)
    booking_row = conn.execute(
        "SELECT COUNT(*) AS bookings, "
        "COALESCE(SUM(students_count), 0) AS students, "
        "SUM(status IN ('booked', 'confirmed')) AS live, "
        "SUM(status = 'completed') AS completed, "
        "SUM(status = 'cancelled') AS cancelled, "
        "SUM(status = 'no_show') AS no_shows, "
        "COALESCE(SUM(CASE WHEN status != 'cancelled' THEN total_cents END), 0) "
        "AS gross_cents, "
        "COALESCE(SUM(CASE WHEN status = 'cancelled' "
        "THEN cancel_fee_cents END), 0) AS cancel_fees_cents, "
        "COALESCE(SUM(CASE WHEN status = 'cancelled' "
        "THEN refund_cents END), 0) AS refunds_cents "
        "FROM lesson_bookings WHERE starts_at >= ? AND starts_at < ?",
        (start, end),
    ).fetchone()
    session_row = conn.execute(
        "SELECT COUNT(*) AS sessions, "
        "COALESCE(SUM(duration_minutes), 0) AS minutes, "
        "COUNT(DISTINCT instructor_id) AS instructors "
        "FROM (SELECT DISTINCT b.instructor_id, b.starts_at, "
        "p.duration_minutes FROM lesson_bookings b "
        "JOIN lesson_products p ON p.id = b.product_id "
        "WHERE b.starts_at >= ? AND b.starts_at < ? "
        "AND b.status IN ('booked', 'confirmed', 'completed'))",
        (start, end),
    ).fetchone()
    fleet = {
        str(row[0]): int(row[1])
        for row in conn.execute(
            "SELECT status, COUNT(*) FROM rental_items GROUP BY status"
        ).fetchall()
    }
    available_by_kind = {
        str(row[0]): int(row[1])
        for row in conn.execute(
            "SELECT kind, COUNT(*) FROM rental_items WHERE status = 'available' GROUP BY kind"
        ).fetchall()
    }
    rental_row = conn.execute(
        "SELECT SUM(status = 'out') AS out_now, "
        "SUM(status = 'out' AND due_at < ?) AS overdue, "
        "COALESCE(SUM(CASE WHEN status = 'returned' AND in_at >= ? "
        "AND in_at < ? THEN total_cents END), 0) AS returned_cents "
        "FROM rentals",
        (as_of_text, start, end),
    ).fetchone()
    overdue_count = int(rental_row["overdue"] or 0)
    gross = int(booking_row["gross_cents"])
    fees = int(booking_row["cancel_fees_cents"])
    return {
        "on": day,
        "as_of": as_of_text,
        "bookings": int(booking_row["bookings"]),
        "students": int(booking_row["students"]),
        "bookings_live": int(booking_row["live"] or 0),
        "bookings_completed": int(booking_row["completed"] or 0),
        "bookings_cancelled": int(booking_row["cancelled"] or 0),
        "bookings_no_show": int(booking_row["no_shows"] or 0),
        "sessions": int(session_row["sessions"]),
        "instructor_minutes": int(session_row["minutes"]),
        "instructors_teaching": int(session_row["instructors"]),
        "lesson_gross_cents": gross,
        "cancel_fees_cents": fees,
        "refunds_cents": int(booking_row["refunds_cents"]),
        "lesson_net_cents": gross + fees,
        "rental_items_by_status": fleet,
        "rental_available_by_kind": available_by_kind,
        "rentals_out": int(rental_row["out_now"] or 0),
        "rentals_overdue": overdue_count,
        "rental_returned_cents": int(rental_row["returned_cents"]),
        "attention": overdue_count,
    }
