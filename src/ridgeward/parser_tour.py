"""Argument definitions for the tour group.

Each leaf is one data row in the spec language shared with the
terrain parser: ``--flag!`` required, ``--flag:int`` typed,
``--flag:default:CHOICES`` a default plus a vocab_tour choice
tuple, ``--flag:flag`` a boolean switch, bare tokens positionals.
"""

from __future__ import annotations

import argparse
from typing import Any

from ridgeward import handlers_tour as h
from ridgeward import vocab_tour
from ridgeward.parser_terrain import add_spec_group

_LEAVES: tuple[tuple[str, str, Any, str], ...] = (
    (
        "product-add",
        "register a tour product: kind, minutes, capacity, price",
        h.cmd_product_add,
        "code --name! --kind!:PRODUCT_KINDS --duration-minutes!:int "
        "--capacity!:int --price-cents!:int --min-age:int=0 "
        "--ability-level:first_time:ABILITY_LEVELS --notes",
    ),
    (
        "product-list",
        "tour products with departure, guest, and revenue counts",
        h.cmd_product_list,
        "--kind:PRODUCT_KINDS --status:PRODUCT_STATUSES --search",
    ),
    (
        "product-show",
        "one product with its departures",
        h.cmd_product_show,
        "code",
    ),
    (
        "product-update",
        "reprice, resize, or retire a product; kind is identity",
        h.cmd_product_update,
        "code --name --duration-minutes:int --capacity:int "
        "--price-cents:int --min-age:int --ability-level:ABILITY_LEVELS "
        "--status:PRODUCT_STATUSES --notes",
    ),
    (
        "departure-add",
        "schedule a departure with a guide; snowcat needs a vehicle",
        h.cmd_departure_add,
        "code --product! --guide! --starts-at! --vehicle --notes",
    ),
    (
        "departure-list",
        "departures with manifest, seats left, and guide qualification",
        h.cmd_departure_list,
        "--product --guide --kind:PRODUCT_KINDS "
        "--status:DEPARTURE_STATUSES --from-on --to-on --search",
    ),
    (
        "departure-show",
        "one departure with bookings, equipment, and incidents",
        h.cmd_departure_show,
        "code",
    ),
    (
        "departure-status",
        "confirm earned, weather-hold, resume, depart, complete, cancel",
        h.cmd_departure_status,
        "code status:DEPARTURE_STATUSES --reason",
    ),
    (
        "booking-add",
        "book a party: ability and age attested, group discount exact",
        h.cmd_booking_add,
        "code --departure! --guest! --party-size!:int "
        "--ability-level!:ABILITY_LEVELS --youngest-age!:int "
        "--waiver-signed:flag --contact --notes",
    ),
    (
        "booking-list",
        "bookings with exact money, waiver state, and no-show history",
        h.cmd_booking_list,
        "--departure --status:BOOKING_STATUSES --from-on --to-on --search",
    ),
    (
        "booking-show",
        "one booking with its equipment issue",
        h.cmd_booking_show,
        "code",
    ),
    (
        "booking-cancel",
        "cancel a party on the exact notice tier, reason required",
        h.cmd_booking_cancel,
        "code --reason --at",
    ),
    (
        "booking-waiver",
        "record a party's signed waiver",
        h.cmd_booking_waiver,
        "code --at",
    ),
    (
        "booking-check-in",
        "check in a waivered party on a confirmed departure",
        h.cmd_booking_check_in,
        "code --at",
    ),
    (
        "booking-no-show",
        "mark a party no-show; the whole total stays as the fee",
        h.cmd_booking_no_show,
        "code --reason --at",
    ),
    (
        "equipment-issue",
        "issue beacon, shovel, and probe counts to a checked-in party",
        h.cmd_equipment_issue,
        "--booking! --beacon:int=0 --shovel:int=0 --probe:int=0 --at --notes",
    ),
    (
        "equipment-return",
        "record returned and lost kit; loss fees exact cents",
        h.cmd_equipment_return,
        "--booking! --beacon-returned:int=0 --shovel-returned:int=0 "
        "--probe-returned:int=0 --beacon-lost:int=0 --shovel-lost:int=0 "
        "--probe-lost:int=0 --at",
    ),
    (
        "equipment-list",
        "kit issues with outstanding counts; outstanding-only exits 1",
        h.cmd_equipment_list,
        "--departure --status:ISSUE_STATUSES --outstanding-only:flag",
    ),
    (
        "incident-add",
        "log an incident or turnaround against a departure",
        h.cmd_incident_add,
        "code --departure! --kind!:INCIDENT_KINDS "
        "--severity!:INCIDENT_SEVERITIES --description! --occurred-at "
        "--guests-affected:int=0 --turnaround-minutes:int=0 --notes",
    ),
    (
        "incident-list",
        "incident and turnaround log; exits 1 on serious entries",
        h.cmd_incident_list,
        "--departure --kind:INCIDENT_KINDS --severity:INCIDENT_SEVERITIES --from-on --to-on",
    ),
    (
        "summary",
        "tour day counts, revenue, holds, waivers; exits 1 on problems",
        h.cmd_summary,
        "--as-of",
    ),
    (
        "revenue",
        "booking revenue by product, kind, or day; exits 1 on refunds",
        h.cmd_revenue,
        "--by:product:REVENUE_GROUPINGS --from-on --to-on",
    ),
    (
        "occupancy",
        "per-departure fullness; exits 1 on holds or unsigned waivers",
        h.cmd_occupancy,
        "--from-on --to-on",
    ),
    (
        "guide-load",
        "tour minutes per guide per day; exits 1 when overloaded",
        h.cmd_guide_load,
        "--from-on --to-on",
    ),
)


def add_tour_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    add_spec_group(
        sub,
        name="tour",
        help_text="guided and snowcat tours: products, departures, bookings, kit, reports",
        dest="tour_command",
        leaves=_LEAVES,
        vocab=vocab_tour,
    )
