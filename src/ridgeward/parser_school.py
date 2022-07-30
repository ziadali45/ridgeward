"""Argument definitions for the ski school and rental group.

Each leaf is one data row in the spec language shared with the
terrain parser: ``--flag!`` required, ``--flag:int`` typed,
``--flag:default:CHOICES`` a default plus a vocab_school choice
tuple, ``--flag:flag`` a boolean switch, bare tokens positionals.
"""

from __future__ import annotations

import argparse
from typing import Any

from ridgeward import handlers_school as h
from ridgeward import vocab_school
from ridgeward.parser_terrain import add_spec_group

_LEAVES: tuple[tuple[str, str, Any, str], ...] = (
    (
        "instructor-add",
        "register an active member as an instructor",
        h.cmd_instructor_add,
        "code --member! --cert-level!:CERT_LEVELS --languages! --disciplines! --notes",
    ),
    (
        "instructor-list",
        "instructors with booking and teaching totals",
        h.cmd_instructor_list,
        "--status:INSTRUCTOR_STATUSES --cert-level:CERT_LEVELS "
        "--discipline:DISCIPLINES --language:LANGUAGES --search",
    ),
    (
        "instructor-show",
        "one instructor with their bookings",
        h.cmd_instructor_show,
        "code",
    ),
    (
        "instructor-status",
        "move an instructor between active, on leave, inactive, retired",
        h.cmd_instructor_status,
        "code status:INSTRUCTOR_STATUSES",
    ),
    (
        "product-add",
        "define a lesson product priced per student in cents",
        h.cmd_product_add,
        "code --name! --kind!:PRODUCT_KINDS --discipline!:DISCIPLINES "
        "--duration-minutes!:int --max-students!:int --price-cents!:int "
        "--cancel-fee-pct:int=50 --notes",
    ),
    (
        "product-list",
        "lesson products with booking and revenue totals",
        h.cmd_product_list,
        "--status:PRODUCT_STATUSES --kind:PRODUCT_KINDS --discipline:DISCIPLINES --search",
    ),
    (
        "product-status",
        "retire a lesson product with no live bookings",
        h.cmd_product_status,
        "code status:PRODUCT_STATUSES",
    ),
    (
        "booking-add",
        "book seats in a lesson; overlap and capacity are refused",
        h.cmd_booking_add,
        "code --product! --instructor! --starts-at! --students-count!:int --notes",
    ),
    (
        "booking-list",
        "lesson bookings with session seats and exact totals",
        h.cmd_booking_list,
        "--status:BOOKING_STATUSES --product --instructor --from-on --to-on --search",
    ),
    (
        "booking-show",
        "one booking with its students and rentals",
        h.cmd_booking_show,
        "code",
    ),
    (
        "booking-advance",
        "confirm, complete, or no-show a booking",
        h.cmd_booking_advance,
        "code status:BOOKING_STATUSES",
    ),
    (
        "booking-cancel",
        "cancel a booking; free 48h out, fee percent inside",
        h.cmd_booking_cancel,
        "code --at",
    ),
    (
        "student-add",
        "register a named student; minors need a guardian",
        h.cmd_student_add,
        "--booking! --name! --age!:int "
        "--ability-level!:ABILITY_LEVELS --guardian-name --guardian-phone",
    ),
    (
        "item-add",
        "register a rental fleet item with size and daily rate",
        h.cmd_item_add,
        "code --kind!:ITEM_KINDS --size! --daily-rate-cents!:int --notes",
    ),
    (
        "item-list",
        "rental fleet with rental and revenue totals",
        h.cmd_item_list,
        "--status:ITEM_STATUSES --kind:ITEM_KINDS --size --search",
    ),
    (
        "item-status",
        "move an item to maintenance, available, or retired",
        h.cmd_item_status,
        "code status:ITEM_STATUSES",
    ),
    (
        "rental-out",
        "send an item out, walk-in or booking-linked",
        h.cmd_rental_out,
        "code --item! --customer-name --booking --out-at --due-at --notes",
    ),
    (
        "rental-in",
        "take an item back; charges per started 24 hours",
        h.cmd_rental_in,
        "code --in-at",
    ),
    (
        "rental-list",
        "rentals with exact charges; overdue-only exits 1 when any",
        h.cmd_rental_list,
        "--status:RENTAL_STATUSES --item --booking --overdue-only:flag --as-of --search",
    ),
    (
        "rental-show",
        "one rental with its damage reports",
        h.cmd_rental_show,
        "code",
    ),
    (
        "rental-damage",
        "report damage against a rental with an exact charge",
        h.cmd_rental_damage,
        "--rental! --description! --charge-cents!:int --reported-at",
    ),
    (
        "summary",
        "one day of bookings, teaching minutes, and fleet state",
        h.cmd_summary,
        "--on --as-of",
    ),
    (
        "revenue",
        "lesson revenue by product or day plus rental totals",
        h.cmd_revenue,
        "--by:product:REVENUE_GROUPINGS --from-on --to-on",
    ),
    (
        "workload",
        "per-instructor sessions, minutes, students, and gross",
        h.cmd_workload,
        "--from-on --to-on",
    ),
    (
        "overdue",
        "rentals out past due with accrued charge; exits 1 when any",
        h.cmd_overdue,
        "--as-of",
    ),
)


def add_school_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    add_spec_group(
        sub,
        name="school",
        help_text="ski school instructors, lessons, bookings, and rentals",
        dest="school_command",
        leaves=_LEAVES,
        vocab=vocab_school,
    )
