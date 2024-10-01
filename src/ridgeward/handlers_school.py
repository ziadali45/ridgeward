"""Handlers for ski school and rental commands.

Declared as data through the shared handler factories; only the
composed detail views stay explicit. Overdue rentals and a summary
carrying them answer negative (exit 1).
"""

from __future__ import annotations

from ridgeward import handlers_common as hc
from ridgeward import (
    school_booking_list,
    school_booking_status,
    school_bookings,
    school_instructors,
    school_products,
    school_rental_moves,
    school_rentals,
    school_reports,
    school_revenue,
    school_students,
    school_workload,
)

cmd_instructor_add = hc.write(
    school_instructors.create_instructor,
    fields=(
        "code",
        ("member_code", "member"),
        "cert_level languages disciplines",
        hc.NOTES,
    ),
)
cmd_instructor_list = hc.read(
    school_instructors.list_instructors,
    fields=("status cert_level discipline language search",),
)
cmd_instructor_status = hc.write(school_instructors.set_instructor_status, positional="code status")
cmd_product_add = hc.write(
    school_products.create_product,
    fields=(
        "code name kind discipline duration_minutes max_students price_cents cancel_fee_pct",
        hc.NOTES,
    ),
)
cmd_product_list = hc.read(school_products.list_products, fields=("status kind discipline search",))
cmd_product_status = hc.write(school_products.set_product_status, positional="code status")
cmd_booking_add = hc.write(
    school_bookings.create_booking,
    fields=(
        "code",
        ("product_code", "product"),
        ("instructor_code", "instructor"),
        "starts_at students_count",
        hc.NOTES,
    ),
)
cmd_booking_list = hc.read(
    school_booking_list.list_bookings,
    fields=(
        "status",
        ("product_code", "product"),
        ("instructor_code", "instructor"),
        "from_on to_on search",
    ),
)
cmd_booking_advance = hc.write(school_booking_status.advance_booking, positional="code status")
cmd_booking_cancel = hc.write(
    school_booking_status.cancel_booking, positional="code", fields=("at",)
)
cmd_student_add = hc.write(
    school_students.add_student,
    fields=(
        ("booking_code", "booking"),
        "name age ability_level guardian_name guardian_phone",
    ),
)
cmd_item_add = hc.write(
    school_rentals.create_item,
    fields=("code kind size daily_rate_cents", hc.NOTES),
)
cmd_item_list = hc.read(school_rentals.list_items, fields=("status kind size search",))
cmd_item_status = hc.write(school_rentals.set_item_status, positional="code status")
cmd_rental_out = hc.write(
    school_rental_moves.rent_out,
    fields=(
        "code",
        ("item_code", "item"),
        "customer_name",
        ("booking_code", "booking"),
        "out_at due_at",
        hc.NOTES,
    ),
)
cmd_rental_in = hc.write(school_rental_moves.rent_in, positional="code", fields=("in_at",))
cmd_rental_list = hc.read(
    school_rental_moves.list_rentals,
    fields=(
        "status",
        ("item_code", "item"),
        ("booking_code", "booking"),
        "overdue_only as_of search",
    ),
    negative=hc.flag_rows_negative("overdue_only"),
)
cmd_rental_damage = hc.write(
    school_rentals.record_damage,
    fields=(
        ("rental_code", "rental"),
        "description charge_cents reported_at",
    ),
)
cmd_summary = hc.attention_read(school_reports.summary, "on as_of")
cmd_revenue = hc.read(school_revenue.revenue, fields=(("group_by", "by"), "from_on to_on"))
cmd_workload = hc.read(school_workload.workload, fields=("from_on to_on",))
cmd_overdue = hc.read(school_workload.overdue, fields=("as_of",), negative=hc.rows_negative)


cmd_instructor_show = hc.detail(
    school_instructors.get_instructor,
    ("bookings", school_booking_list.list_bookings, "instructor_code"),
)


cmd_booking_show = hc.detail(
    school_bookings.get_booking,
    ("students", school_students.list_students, "@raw_id"),
    ("rentals", school_rental_moves.list_rentals, "booking_code"),
)


cmd_rental_show = hc.detail(
    school_rentals.get_rental, ("damage", school_rentals.list_damage, "@raw_id")
)
