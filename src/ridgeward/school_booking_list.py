"""Lesson booking listing by status, product, and instructor.

Selling a booking and guarding the instructor's time stay in
``school_bookings``; this module lists the sold lessons inside
an optional date window, each row carrying its session seats
and rentals total from the register select.
"""

from __future__ import annotations

from ridgeward import (
    records,
    school_common,
    school_instructors,
    school_products,
    timeutil,
    validation,
    vocab_school,
)
from ridgeward.school_bookings import _FIELDS, _SELECT


def list_bookings(
    conn: records.Connection, *, status: str | None = None, product_code: str | None = None,
    instructor_code: str | None = None, from_on: str | None = None, to_on: str | None = None,
    search: str | None = None
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab_school.BOOKING_STATUSES)
    product_id = (
        records.record_id(school_products.get_product(conn, product_code)) if product_code else None
    )
    instructor_id = (
        records.record_id(school_instructors.get_instructor(conn, instructor_code))
        if instructor_code
        else None
    )
    start_day, end_day = school_common.date_range(from_on, to_on)
    from_text = timeutil.format_date(start_day) if start_day else None
    to_text = school_common.day_end_text(end_day) if end_day else None
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _SELECT + "WHERE (? IS NULL OR b.status = ?) AND (? IS NULL OR b.product_id = ?) "
        "AND (? IS NULL OR b.instructor_id = ?) "
        "AND (? IS NULL OR b.starts_at >= ?) AND (? IS NULL OR b.starts_at < ?) "
        "AND (? IS NULL OR b.code LIKE ? ESCAPE '\\' "
        "OR p.code LIKE ? ESCAPE '\\' OR i.code LIKE ? ESCAPE '\\') "
        "ORDER BY b.starts_at, b.code",
        (clean_status,) * 2
        + (product_id,) * 2
        + (instructor_id,) * 2
        + (from_text,) * 2
        + (to_text,) * 2
        + (pattern,) * 4,
    ).fetchall()
    return [records.row_dict(row, _FIELDS) for row in rows]
