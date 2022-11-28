"""Handlers for spa and wellness centre commands.

Declared as data through the shared handler factories; only the
composed booking detail view stays explicit.
Problem reports answer negative: a summary with an open pool
lacking an in-range check, out-of-range chemistry, or no-shows,
a revenue window that refunded anything, a utilisation window
holding a room in maintenance, a quality window with
out-of-range or unchecked pools, and an out-of-range-only water
check list that found any.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_common as hc
from ridgeward import (
    spa_addons,
    spa_bookings,
    spa_packages,
    spa_reports,
    spa_rooms,
    spa_shifts,
    spa_therapists,
    spa_treatments,
    spa_water,
)
from ridgeward.config import Settings
from ridgeward.store import Store

cmd_room_add = hc.write(spa_rooms.create_room, fields=("code name zone kind capacity", hc.NOTES))
cmd_room_list = hc.read(spa_rooms.list_rooms, fields=("kind zone status search",))
cmd_room_update = hc.write(
    spa_rooms.update_room, positional=("code",), fields=("name capacity status reason at notes",)
)
cmd_treatment_add = hc.write(
    spa_treatments.create_treatment,
    fields=(
        "code name kind duration_minutes price_cents qualification",
        ("contraindications", "contraindications", hc.split_csv),
        hc.NOTES,
    ),
)
cmd_treatment_list = hc.read(
    spa_treatments.list_treatments, fields=("kind qualification status search",)
)
cmd_treatment_update = hc.write(
    spa_treatments.update_treatment,
    positional=("code",),
    fields=(
        "name duration_minutes price_cents qualification status notes",
        (
            "contraindications",
            "contraindications",
            lambda value: hc.split_csv(value) if isinstance(value, str) else None,
        ),
    ),
)
cmd_therapist_add = hc.write(
    spa_therapists.create_therapist,
    fields=(
        "code",
        ("member_code", "member"),
        ("qualifications", "qualifications", hc.split_csv),
        "turnaround_minutes",
        hc.NOTES,
    ),
)
cmd_therapist_list = hc.read(
    spa_therapists.list_therapists, fields=("status qualification search",)
)
cmd_therapist_update = hc.write(
    spa_therapists.update_therapist,
    positional=("code",),
    fields=(
        "turnaround_minutes status notes",
        (
            "qualifications",
            "qualifications",
            lambda value: hc.split_csv(value) if isinstance(value, str) else None,
        ),
    ),
)
cmd_shift_add = hc.write(
    spa_shifts.create_shift,
    fields=("code", ("therapist_code", "therapist"), "starts_at ends_at", hc.NOTES),
)
cmd_shift_list = hc.read(
    spa_shifts.list_shifts, fields=(("therapist_code", "therapist"), "from_on to_on")
)
cmd_booking_add = hc.write(
    spa_bookings.create_booking,
    fields=(
        "code",
        ("treatment_code", "treatment"),
        ("room_code", "room"),
        ("therapist_code", "therapist"),
        ("guest_name", "guest"),
        "starts_at party_size",
        ("guest_conditions", "conditions", hc.split_csv),
        "member_discount",
        ("package_code", "package"),
        ("contact", "contact", hc.text_or_blank),
        hc.NOTES,
    ),
)
cmd_booking_list = hc.read(
    spa_bookings.list_bookings,
    fields=(
        ("therapist_code", "therapist"),
        ("room_code", "room"),
        ("treatment_code", "treatment"),
        "status from_on to_on search",
    ),
)
cmd_booking_status = hc.write(
    spa_bookings.set_booking_status,
    positional=("code", "status"),
    fields=("reason", ("settled_at_text", "at")),
)
cmd_package_add = hc.write(
    spa_packages.create_package,
    fields=(
        "code",
        ("guest_name", "guest"),
        "sessions_total price_cents expires_on",
        ("treatment_code", "treatment"),
        "purchased_on",
        hc.NOTES,
    ),
)
cmd_package_list = hc.read(
    spa_packages.list_packages,
    fields=("status", ("guest_name", "guest"), ("guest_search", "search"), "from_on to_on"),
)
cmd_package_cancel = hc.write(spa_packages.cancel_package, positional=("code",), fields=("reason",))
cmd_addon_add = hc.write(
    spa_addons.add_addon,
    fields=(("booking_code", "booking"), "name kind quantity unit_price_cents", hc.NOTES),
)
cmd_water_check_add = hc.write(
    spa_water.record_water_check,
    fields=(("room_code", "room"), "chlorine_x10 ph_x10 temperature_x10 at", hc.NOTES),
)
cmd_water_check_list = hc.read(
    spa_water.list_water_checks,
    fields=(("room_code", "room"), "out_of_range_only from_on to_on"),
    negative=hc.flag_rows_negative("out_of_range_only"),
)
cmd_summary = hc.read(spa_reports.summary, fields=("as_of",), negative=hc.key_negative("attention"))
cmd_revenue = hc.read(
    spa_reports.revenue,
    fields=(("grouping", "by"), "from_on to_on"),
    negative=hc.key_negative("refunds_total"),
)
cmd_utilisation = hc.read(
    spa_reports.utilisation, fields=("from_on to_on",), negative=hc.key_negative("attention")
)
cmd_quality = hc.read(
    spa_reports.quality, fields=("from_on to_on",), negative=hc.key_negative("attention")
)


def cmd_booking_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    booking = spa_bookings.get_booking(store.conn, args.code)
    booking["addons"] = spa_addons.list_addons(store.conn, booking_code=args.code)
    return booking, 0
