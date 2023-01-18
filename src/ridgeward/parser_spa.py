"""Argument definitions for the spa group.

Each leaf is one data row in the spec language shared with the
terrain parser: ``--flag!`` required, ``--flag:int`` typed,
``--flag:default:CHOICES`` a default plus a vocab_spa choice
tuple, ``--flag:flag`` a boolean switch, bare tokens positionals.
"""

from __future__ import annotations

import argparse
from typing import Any

from ridgeward import handlers_spa as h
from ridgeward import vocab_spa
from ridgeward.parser_terrain import add_spec_group

_LEAVES: tuple[tuple[str, str, Any, str], ...] = (
    (
        "room-add",
        "register a room: zone, kind, capacity; starts closed",
        h.cmd_room_add,
        "code --name! --zone!:ROOM_ZONES --kind!:ROOM_KINDS --capacity!:int --notes",
    ),
    (
        "room-list",
        "rooms with booking, minute, and water-check counts",
        h.cmd_room_list,
        "--kind:ROOM_KINDS --zone:ROOM_ZONES --status:ROOM_STATUSES --search",
    ),
    (
        "room-update",
        "open (pool earned by water check), close, maintain, retire",
        h.cmd_room_update,
        "code --name --capacity:int --status:ROOM_STATUSES --reason --at --notes",
    ),
    (
        "treatment-add",
        "register a treatment: minutes, price, qualification, safety",
        h.cmd_treatment_add,
        "code --name! --kind!:TREATMENT_KINDS --duration-minutes!:int "
        "--price-cents!:int --qualification!:QUALIFICATIONS "
        "--contraindications --notes",
    ),
    (
        "treatment-list",
        "treatments with booking, revenue, and package counts",
        h.cmd_treatment_list,
        "--kind:TREATMENT_KINDS --qualification:QUALIFICATIONS "
        "--status:TREATMENT_STATUSES --search",
    ),
    (
        "treatment-update",
        "reprice, retime, requalify, or retire; kind is identity",
        h.cmd_treatment_update,
        "code --name --duration-minutes:int --price-cents:int "
        "--qualification:QUALIFICATIONS --contraindications "
        "--status:TREATMENT_STATUSES --notes",
    ),
    (
        "therapist-add",
        "link a member as therapist: qualifications, buffer minutes",
        h.cmd_therapist_add,
        "code --member! --qualifications --turnaround-minutes:int=15 --notes",
    ),
    (
        "therapist-list",
        "therapists with shift, booking, and minute counts",
        h.cmd_therapist_list,
        "--status:THERAPIST_STATUSES --qualification:QUALIFICATIONS --search",
    ),
    (
        "therapist-update",
        "requalify, retune buffer, leave, return, or retire",
        h.cmd_therapist_update,
        "code --qualifications --turnaround-minutes:int --status:THERAPIST_STATUSES --notes",
    ),
    (
        "shift-add",
        "schedule a therapist shift window; overlaps refused",
        h.cmd_shift_add,
        "code --therapist! --starts-at! --ends-at! --notes",
    ),
    (
        "shift-list",
        "shift windows with booking counts",
        h.cmd_shift_list,
        "--therapist --from-on --to-on",
    ),
    (
        "booking-add",
        "book a guest: qualified therapist, buffer, exact money",
        h.cmd_booking_add,
        "code --treatment! --room! --therapist! --guest! --starts-at! "
        "--party-size:int=1 --conditions --member-discount:flag "
        "--package --contact --notes",
    ),
    (
        "booking-list",
        "bookings with exact money and guest no-show history",
        h.cmd_booking_list,
        "--therapist --room --treatment --status:BOOKING_STATUSES --from-on --to-on --search",
    ),
    ("booking-show", "one booking with its add-on lines", h.cmd_booking_show, "code"),
    (
        "booking-status",
        "confirm earned, complete, cancel on tier, or no-show",
        h.cmd_booking_status,
        "code status:BOOKING_STATUSES --reason --at",
    ),
    (
        "package-add",
        "sell a session package: sessions, price, expiry",
        h.cmd_package_add,
        "code --guest! --sessions-total!:int --price-cents!:int "
        "--expires-on! --treatment --purchased-on --notes",
    ),
    (
        "package-list",
        "packages with exact sessions used and remaining",
        h.cmd_package_list,
        "--status:PACKAGE_STATUSES --guest --from-on --to-on --search",
    ),
    (
        "package-cancel",
        "cancel a package terminally, reason required",
        h.cmd_package_cancel,
        "code --reason",
    ),
    (
        "addon-add",
        "ring a retail add-on onto a live booking, exact cents",
        h.cmd_addon_add,
        "--booking! --name! --kind:retail:ADDON_KINDS "
        "--quantity:int=1 --unit-price-cents!:int --notes",
    ),
    (
        "water-check-add",
        "record pool chlorine/pH tenths; out of range closes it",
        h.cmd_water_check_add,
        "--room! --chlorine-x10!:int --ph-x10!:int --temperature-x10:int --at --notes",
    ),
    (
        "water-check-list",
        "water checks; out-of-range-only exits 1 when any",
        h.cmd_water_check_list,
        "--room --out-of-range-only:flag --from-on --to-on",
    ),
    ("summary", "spa day counts, revenue, pools, packages; exits 1", h.cmd_summary, "--as-of"),
    (
        "revenue",
        "booking revenue by treatment/therapist/room/day; exits 1",
        h.cmd_revenue,
        "--by:treatment:REVENUE_GROUPINGS --from-on --to-on",
    ),
    (
        "utilisation",
        "booked minutes vs room/shift capacity; exits 1",
        h.cmd_utilisation,
        "--from-on --to-on",
    ),
    (
        "quality",
        "pool chemistry averages and unchecked pools; exits 1",
        h.cmd_quality,
        "--from-on --to-on",
    ),
)


def add_spa_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    add_spec_group(
        sub,
        name="spa",
        help_text="spa and wellness: rooms, treatments, therapists, bookings, pools",
        dest="spa_command",
        leaves=_LEAVES,
        vocab=vocab_spa,
    )
