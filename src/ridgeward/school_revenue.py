"""School and rental revenue by product, instructor, or day.

Split from ``school_reports``, which keeps the day summary.
Revenue counts a booking's snapshotted total while it
stands and, once cancelled, only the fee kept; the refund
is reported alongside so the day reconciles to the cent.
"""

from __future__ import annotations

from ridgeward import records, school_common, timeutil, validation, vocab_school


def _range_bounds(from_on: str | None, to_on: str | None) -> tuple[str | None, str | None]:
    start_day, end_day = school_common.date_range(from_on, to_on)
    start = timeutil.format_date(start_day) if start_day else None
    end = school_common.day_end_text(end_day) if end_day else None
    return start, end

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

def _revenue_row(row: records.Row, key_fields: tuple[str, ...]) -> dict[str, object]:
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
    conn: records.Connection, *, group_by: str = "product", from_on: str | None = None,
    to_on: str | None = None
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
    totals = records.row_totals(
        result_rows,
        (
            "bookings",
            "students",
            "gross_cents",
            "cancel_fees_cents",
            "refunds_cents",
            "net_cents",
            "cancelled",
            "completed",
            "no_shows",
        ),
    )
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
