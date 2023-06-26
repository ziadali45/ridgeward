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


def rental_yield(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Rental fleet utilisation and net per item-day, per kind.

    Returned rentals in the window state charge, damage, and
    total; periods are started 24-hour periods, so utilisation
    can pass one hundred percent on late returns and says so.
    Item-days are non-retired items times window days. Items
    still out past due at the window end exit 1.
    """
    first, last = cc.required_window(from_on, to_on)
    days = (last - first).days + 1
    fleet = cc.query(
        conn,
        "SELECT kind, COUNT(*) AS items, "
        "COALESCE(SUM(status = 'available'), 0) AS available, "
        "COALESCE(SUM(status = 'rented'), 0) AS rented, "
        "COALESCE(SUM(status = 'maintenance'), 0) AS maintenance "
        "FROM rental_items WHERE status != 'retired' GROUP BY kind ORDER BY kind",
    )
    returned = cc.query(
        conn,
        "SELECT i.kind AS kind, COUNT(*) AS rentals, "
        "COALESCE(SUM(r.periods), 0) AS periods, "
        "COALESCE(SUM(r.charge_cents), 0) AS charge_cents, "
        "COALESCE(SUM(r.damage_cents), 0) AS damage_cents, "
        "COALESCE(SUM(r.total_cents), 0) AS total_cents "
        "FROM rentals r JOIN rental_items i ON i.id = r.item_id "
        "WHERE r.status = 'returned' AND date(r.in_at) >= ? AND date(r.in_at) <= ? "
        "GROUP BY i.kind",
        (cc.day_text(first), cc.day_text(last)),
    )
    money_by_kind = {str(row["kind"]): row for row in returned}
    overdue = cc.query(
        conn,
        "SELECT i.kind AS kind, COUNT(*) AS overdue FROM rentals r "
        "JOIN rental_items i ON i.id = r.item_id "
        "WHERE r.status = 'out' AND date(r.due_at) < ? GROUP BY i.kind",
        (cc.day_text(last),),
    )
    overdue_by_kind = {str(row["kind"]): int(row["overdue"]) for row in overdue}
    rows: list[dict[str, object]] = []
    for kind_row in fleet:
        kind = str(kind_row["kind"])
        items = int(kind_row["items"])
        money = money_by_kind.get(kind)
        periods = int(money["periods"]) if money else 0
        total = int(money["total_cents"]) if money else 0
        rows.append(
            {
                "group": kind,
                "items": items,
                "available": int(kind_row["available"]),
                "rented": int(kind_row["rented"]),
                "maintenance": int(kind_row["maintenance"]),
                "item_days": items * days,
                "rentals_returned": int(money["rentals"]) if money else 0,
                "periods": periods,
                "charge_cents": int(money["charge_cents"]) if money else 0,
                "damage_cents": int(money["damage_cents"]) if money else 0,
                "total_cents": total,
                "utilisation_bps": cc.bps(periods, items * days),
                "net_per_item_day_cents": cc.per_unit(total, items * days),
                "damage_bps": cc.bps(
                    int(money["damage_cents"]) if money else 0, total
                ),
                "overdue_out": overdue_by_kind.get(kind, 0),
            }
        )
    totals = {
        field: sum(cc.num(row, field) for row in rows)
        for field in ("items", "item_days", "rentals_returned", "periods",
                      "total_cents", "overdue_out")
    }
    totals["utilisation_bps"] = cc.bps(totals["periods"], totals["item_days"])
    totals["net_per_item_day_cents"] = cc.per_unit(
        totals["total_cents"], totals["item_days"]
    )
    return {
        "from_on": cc.day_text(first),
        "to_on": cc.day_text(last),
        "days": days,
        "rows": rows,
        "totals": totals,
        "attention": totals["overdue_out"],
    }
