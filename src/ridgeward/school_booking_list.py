"""Lesson booking listing by status, product, and instructor.

Selling a booking and guarding the instructor's time stay in
``school_bookings``; this module declares the sold-lesson list
on the shared window listing -- equality filters, an inclusive
start-date window, and search over booking, product, and
instructor codes -- each row carrying its session seats and
rentals total from the register select.
"""

from __future__ import annotations

from ridgeward import records, vocab_school
from ridgeward.register_window import window_listing
from ridgeward.school_bookings import _FIELDS, _SELECT
from ridgeward.school_instructors import get_instructor
from ridgeward.school_products import get_product

list_bookings = window_listing(
    _SELECT,
    (
        ("status", "b.status", vocab_school.BOOKING_STATUSES),
        ("product_code", "b.product_id", records.id_filter(get_product)),
        ("instructor_code", "b.instructor_id", records.id_filter(get_instructor)),
    ),
    date_column="b.starts_at",
    order_by="b.starts_at, b.code",
    search_columns=("b.code", "p.code", "i.code"),
    mapper=records.row_mapper(_FIELDS),
)
