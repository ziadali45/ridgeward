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

import sqlite3

from ridgeward import records, school_common, timeutil, validation, vocab_school


def _day_bounds(on: str | None) -> tuple[str, str, str]:
    day = timeutil.parse_date(on, "on") if on else timeutil.today_utc()
    start = timeutil.format_date(day)
    end = school_common.day_end_text(day)
    return start, start, end


def _range_bounds(from_on: str | None, to_on: str | None) -> tuple[str | None, str | None]:
    start_day, end_day = school_common.date_range(from_on, to_on)
    start = timeutil.format_date(start_day) if start_day else None
    end = school_common.day_end_text(end_day) if end_day else None
    return start, end


def summary(
    conn: sqlite3.Connection, *, on: str | None = None, as_of: str | None = None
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


_REVENUE_AGGREGATES = (
    "COUNT(*) AS bookings, COALESCE(SUM(b.students_count), 0) AS students, "
    "COALESCE(SUM(CASE WHEN b.status != 'cancelled' THEN b.total_cents END), 0) "
    "AS gross_cents, "
    "COALESCE(SUM(CASE WHEN b.status = 'cancelled' "
    "THEN b.cancel_fee_cents END), 0) AS cancel_fees_cents, "
    "COALESCE(SUM(CASE WHEN b.status = 'cancelled' "
    "THEN b.refund_cents END), 0) AS refunds_cents, "
    "SUM(b.status = 'cancelled') AS cancelled, "
    "SUM(b.status = 'completed') AS completed, "
    "SUM(b.status = 'no_show') AS no_shows "
)


def _revenue_row(row: sqlite3.Row, key_fields: tuple[str, ...]) -> dict[str, object]:
    result = records.row_dict(
        row,
        (
            *key_fields,
            "bookings",
            "students",
            "gross_cents",
            "cancel_fees_cents",
            "refunds_cents",
            "cancelled",
            "completed",
            "no_shows",
        ),
    )
    result["net_cents"] = int(str(result["gross_cents"])) + int(str(result["cancel_fees_cents"]))
    return result


def revenue(
    conn: sqlite3.Connection,
    *,
    group_by: str = "product",
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Lesson revenue by product or by lesson day, exact cents."""
    clean_by = validation.require_choice(group_by, "by", vocab_school.REVENUE_GROUPINGS)
    start, end = _range_bounds(from_on, to_on)
    bounds = "WHERE (? IS NULL OR b.starts_at >= ?) AND (? IS NULL OR b.starts_at < ?) "
    params = (start,) * 2 + (end,) * 2
    if clean_by == "product":
        rows = conn.execute(
            "SELECT p.code AS product_code, p.name AS product_name, "
            "p.kind AS product_kind, "
            + _REVENUE_AGGREGATES
            + "FROM lesson_bookings b JOIN lesson_products p ON p.id = b.product_id "
            + bounds
            + "GROUP BY p.id ORDER BY p.code",
            params,
        ).fetchall()
        key_fields: tuple[str, ...] = ("product_code", "product_name", "product_kind")
    else:
        rows = conn.execute(
            "SELECT substr(b.starts_at, 1, 10) AS day, "
            + _REVENUE_AGGREGATES
            + "FROM lesson_bookings b "
            + bounds
            + "GROUP BY day ORDER BY day",
            params,
        ).fetchall()
        key_fields = ("day",)
    result_rows = [_revenue_row(row, key_fields) for row in rows]
    totals: dict[str, int] = {}
    for field in (
        "bookings",
        "students",
        "gross_cents",
        "cancel_fees_cents",
        "refunds_cents",
        "net_cents",
        "cancelled",
        "completed",
        "no_shows",
    ):
        totals[field] = sum(int(str(row[field])) for row in result_rows)
    rental_row = conn.execute(
        "SELECT COUNT(*) AS rentals_returned, "
        "COALESCE(SUM(charge_cents), 0) AS rental_charge_cents, "
        "COALESCE(SUM(damage_cents), 0) AS rental_damage_cents, "
        "COALESCE(SUM(total_cents), 0) AS rental_total_cents "
        "FROM rentals WHERE status = 'returned' "
        "AND (? IS NULL OR in_at >= ?) AND (? IS NULL OR in_at < ?)",
        params,
    ).fetchone()
    return {
        "by": clean_by,
        "from_on": from_on,
        "to_on": to_on,
        "rows": result_rows,
        "totals": totals,
        "rentals_returned": int(rental_row["rentals_returned"]),
        "rental_charge_cents": int(rental_row["rental_charge_cents"]),
        "rental_damage_cents": int(rental_row["rental_damage_cents"]),
        "rental_total_cents": int(rental_row["rental_total_cents"]),
        "combined_net_cents": totals["net_cents"] + int(rental_row["rental_total_cents"]),
    }


def workload(
    conn: sqlite3.Connection,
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


def overdue(conn: sqlite3.Connection, *, as_of: str | None = None) -> list[dict[str, object]]:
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
