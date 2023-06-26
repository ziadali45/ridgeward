"""Commerce people reports: school, rentals, and guest impact.

Instructors, rental fleet, and guest feedback are capacity
with names attached. These leaves keep the same discipline
as the yield family -- a stated denominator beside exact
money -- while stating plainly where a figure is service
quality rather than revenue.
"""

from __future__ import annotations

import sqlite3

from ridgeward import commerce_common as cc


def school_yield(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Lesson fill and net per teaching hour, per instructor.

    Places are the product maximum summed over bookings that
    still teach (booked, confirmed, completed); students are
    theirs. Net follows school revenue -- non-cancelled
    totals plus cancellation fees -- so a cancelled lesson
    yields its fee without consuming places or minutes.
    """
    start, end = cc.window(from_on, to_on)
    found = cc.query(
        conn,
        "SELECT i.code AS grp, COUNT(b.id) AS bookings, "
        "COALESCE(SUM(CASE WHEN b.status IN ('booked', 'confirmed', 'completed') "
        "THEN b.students_count ELSE 0 END), 0) AS students, "
        "COALESCE(SUM(CASE WHEN b.status IN ('booked', 'confirmed', 'completed') "
        "THEN p.max_students ELSE 0 END), 0) AS places, "
        "COALESCE(SUM(CASE WHEN b.status IN ('booked', 'confirmed', 'completed') "
        "THEN p.duration_minutes ELSE 0 END), 0) AS teaching_minutes, "
        "COALESCE(SUM(CASE WHEN b.status = 'cancelled' THEN b.cancel_fee_cents "
        "WHEN b.status = 'no_show' THEN b.total_cents ELSE b.total_cents END), 0) "
        "AS net_cents, "
        "COALESCE(SUM(b.status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(b.status = 'no_show'), 0) AS no_shows "
        "FROM school_instructors i "
        "LEFT JOIN lesson_bookings b ON b.instructor_id = i.id "
        "AND (? IS NULL OR date(b.starts_at) >= ?) "
        "AND (? IS NULL OR date(b.starts_at) <= ?) "
        "LEFT JOIN lesson_products p ON p.id = b.product_id "
        "GROUP BY i.code ORDER BY i.code",
        (start, start, end, end),
    )
    rows: list[dict[str, object]] = []
    for entry in found:
        students = int(entry["students"])
        places = int(entry["places"])
        minutes = int(entry["teaching_minutes"])
        net = int(entry["net_cents"])
        rows.append(
            {
                "group": str(entry["grp"]),
                "bookings": int(entry["bookings"]),
                "students": students,
                "places": places,
                "fill_bps": cc.bps(students, places),
                "teaching_minutes": minutes,
                "cancelled": int(entry["cancelled"]),
                "no_shows": int(entry["no_shows"]),
                "net_cents": net,
                "net_per_student_cents": cc.per_unit(net, students),
                "net_per_teaching_hour_cents": cc.per_unit(net * 60, minutes),
                "students_per_lesson_x10": cc.average_x10(
                    students,
                    int(entry["bookings"]) - int(entry["cancelled"]) - int(entry["no_shows"]),
                ),
            }
        )
    totals = {
        field: sum(cc.num(row, field) for row in rows)
        for field in ("bookings", "students", "places", "teaching_minutes", "net_cents")
    }
    totals["fill_bps"] = cc.bps(totals["students"], totals["places"])
    totals["net_per_teaching_hour_cents"] = cc.per_unit(
        totals["net_cents"] * 60, totals["teaching_minutes"]
    )
    return {
        "from_on": start,
        "to_on": end,
        "rows": rows,
        "totals": totals,
        "attention": sum(
            1 for row in rows if cc.num(row, "students") > cc.num(row, "places")
        ),
    }
