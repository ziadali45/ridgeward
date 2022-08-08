"""Handlers for ski school and rental commands.

Declared as data through the shared handler factories; only the
composed detail views stay explicit. Overdue rentals and a summary
carrying them answer negative (exit 1).
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_common as hc
from ridgeward import (
    school_bookings,
    school_instructors,
    school_products,
    school_rentals,
    school_reports,
)
from ridgeward.config import Settings
from ridgeward.store import Store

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
cmd_instructor_status = hc.write(
    school_instructors.set_instructor_status, positional=("code", "status")
)
cmd_product_add = hc.write(
    school_products.create_product,
    fields=(
        "code name kind discipline duration_minutes max_students price_cents cancel_fee_pct",
        hc.NOTES,
    ),
)
cmd_product_list = hc.read(school_products.list_products, fields=("status kind discipline search",))
cmd_product_status = hc.write(school_products.set_product_status, positional=("code", "status"))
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
    school_bookings.list_bookings,
    fields=(
        "status",
        ("product_code", "product"),
        ("instructor_code", "instructor"),
        "from_on to_on search",
    ),
)
cmd_booking_advance = hc.write(school_bookings.advance_booking, positional=("code", "status"))
cmd_booking_cancel = hc.write(school_bookings.cancel_booking, positional=("code",), fields=("at",))
cmd_student_add = hc.write(
    school_bookings.add_student,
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
cmd_item_status = hc.write(school_rentals.set_item_status, positional=("code", "status"))
cmd_rental_out = hc.write(
    school_rentals.rent_out,
    fields=(
        "code",
        ("item_code", "item"),
        "customer_name",
        ("booking_code", "booking"),
        "out_at due_at",
        hc.NOTES,
    ),
)
cmd_rental_in = hc.write(school_rentals.rent_in, positional=("code",), fields=("in_at",))
cmd_rental_list = hc.read(
    school_rentals.list_rentals,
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
cmd_summary = hc.read(
    school_reports.summary,
    fields=("on as_of",),
    negative=hc.key_negative("attention"),
)
cmd_revenue = hc.read(school_reports.revenue, fields=(("group_by", "by"), "from_on to_on"))
cmd_workload = hc.read(school_reports.workload, fields=("from_on to_on",))
cmd_overdue = hc.read(school_reports.overdue, fields=("as_of",), negative=hc.rows_negative)


def cmd_instructor_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    instructor = school_instructors.get_instructor(store.conn, args.code)
    instructor["bookings"] = school_bookings.list_bookings(store.conn, instructor_code=args.code)
    return instructor, 0


def cmd_booking_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    booking = school_bookings.get_booking(store.conn, args.code)
    booking["students"] = school_bookings.list_students(store.conn, booking["id"])
    booking["rentals"] = school_rentals.list_rentals(store.conn, booking_code=args.code)
    return booking, 0


def cmd_rental_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    rental = school_rentals.get_rental(store.conn, args.code)
    rental["damage"] = school_rentals.list_damage(store.conn, rental["id"])
    return rental, 0
