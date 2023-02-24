"""Argument definitions for the banquet group.

Each leaf is one data row in the spec language shared with the
terrain parser: ``--flag!`` required, ``--flag:int`` typed,
``--flag:default:CHOICES`` a default plus a vocab_banquet
choice tuple, ``--flag:flag`` a boolean switch, bare tokens
positionals.
"""

from __future__ import annotations

import argparse
from typing import Any

from ridgeward import handlers_banquet as h
from ridgeward import vocab_banquet
from ridgeward.parser_terrain import add_spec_group

_LEAVES: tuple[tuple[str, str, Any, str], ...] = (
    (
        "space-add",
        "register a space: layout capacities, rental; starts closed",
        h.cmd_space_add,
        "code --name! --kind!:SPACE_KINDS --seated-capacity!:int "
        "--standing-capacity!:int --theatre-capacity!:int "
        "--cabaret-capacity!:int --rental-cents!:int --notes",
    ),
    (
        "space-list",
        "spaces with booking and guest counts, layout filter",
        h.cmd_space_list,
        "--kind:SPACE_KINDS --status:SPACE_STATUSES --layout:LAYOUTS "
        "--min-capacity:int --search",
    ),
    (
        "space-update",
        "resize, reprice, open, close, maintain, retire",
        h.cmd_space_update,
        "code --name --seated-capacity:int --standing-capacity:int "
        "--theatre-capacity:int --cabaret-capacity:int --rental-cents:int "
        "--status:SPACE_STATUSES --reason --notes",
    ),
    (
        "package-add",
        "register a package: per-head price, minimum, inclusions",
        h.cmd_package_add,
        "code --name! --kind!:PACKAGE_KINDS --per-head-cents!:int "
        "--minimum-guests!:int --inclusions --notes",
    ),
    (
        "package-list",
        "packages with booking, guest, and booked-cent counts",
        h.cmd_package_list,
        "--kind:PACKAGE_KINDS --status:PACKAGE_STATUSES "
        "--inclusion:INCLUSIONS --search",
    ),
    (
        "package-update",
        "reprice, reminimum, reinclusion, or retire; kind is identity",
        h.cmd_package_update,
        "code --name --per-head-cents:int --minimum-guests:int "
        "--inclusions --status:PACKAGE_STATUSES --notes",
    ),
    (
        "coordinator-add",
        "link a member as coordinator: specialties",
        h.cmd_coordinator_add,
        "code --member! --specialties --notes",
    ),
    (
        "coordinator-list",
        "coordinators with booking, guest, milestone counts",
        h.cmd_coordinator_list,
        "--status:COORDINATOR_STATUSES --specialty:COORDINATOR_SPECIALTIES --search",
    ),
    (
        "coordinator-update",
        "respecialise, leave, return, or retire",
        h.cmd_coordinator_update,
        "code --specialties --status:COORDINATOR_STATUSES --notes",
    ),
    (
        "booking-add",
        "enquire: space, package, layout, guests, exact money",
        h.cmd_booking_add,
        "code --space! --package! --client! --starts-at! --ends-at! "
        "--kind:wedding:EVENT_KINDS --layout:seated:LAYOUTS --guests!:int "
        "--coordinator --contact --notes",
    ),
    (
        "booking-list",
        "bookings with exact money, paid, and balance",
        h.cmd_booking_list,
        "--space --package --coordinator --status:BOOKING_STATUSES "
        "--kind:EVENT_KINDS --from-on --to-on --search",
    ),
    (
        "booking-show",
        "one booking: payments, menu, tastings, vendors, timeline",
        h.cmd_booking_show,
        "code",
    ),
    (
        "booking-update",
        "resize guests, relayout, reassign, reschedule; money re-derives",
        h.cmd_booking_update,
        "code --guests:int --layout:LAYOUTS --coordinator "
        "--starts-at --ends-at --contact --notes",
    ),
    (
        "booking-status",
        "confirm earned, complete, or cancel on tier",
        h.cmd_booking_status,
        "code status:BOOKING_STATUSES --reason --at",
    ),
    (
        "deposit-add",
        "record a payment against the deposit schedule balance",
        h.cmd_deposit_add,
        "--booking! --amount-cents!:int --kind:deposit:PAYMENT_KINDS "
        "--method:card:PAYMENT_METHODS --paid-on --notes",
    ),
    (
        "menu-add",
        "ring a per-head menu upgrade onto a live booking",
        h.cmd_menu_add,
        "--booking! --course!:MENU_COURSES --name! --per-head-cents!:int --notes",
    ),
    (
        "tasting-add",
        "record a menu tasting before the event day",
        h.cmd_tasting_add,
        "--booking! --scheduled-on! --attendees!:int --fee-cents:int=0 "
        "--outcome:pending:TASTING_OUTCOMES --notes",
    ),
    (
        "vendor-add",
        "coordinate a vendor for a booking at an exact fee",
        h.cmd_vendor_add,
        "--booking! --kind!:VENDOR_KINDS --name! --fee-cents!:int "
        "--status:booked:VENDOR_STATUSES --contact --notes",
    ),
    (
        "milestone-add",
        "put a dated step on a booking timeline",
        h.cmd_milestone_add,
        "code --booking! --kind!:MILESTONE_KINDS --title! --due-on! --notes",
    ),
    (
        "milestone-complete",
        "record a timeline step done, exactly when",
        h.cmd_milestone_complete,
        "code --at --notes",
    ),
    (
        "staffing-set",
        "roster servers, bartenders, chefs against exact ratios",
        h.cmd_staffing_set,
        "--booking! --servers!:int --bartenders!:int --chefs!:int --notes",
    ),
    (
        "invoice-settle",
        "settle a completed booking invoice paid in full",
        h.cmd_invoice_settle,
        "code --at",
    ),
    (
        "summary",
        "banquet day counts, pipeline, overdue steps; exits 1",
        h.cmd_summary,
        "--as-of",
    ),
    (
        "revenue",
        "booking revenue by space/package/kind/month; exits 1",
        h.cmd_revenue,
        "--by:space:REVENUE_GROUPINGS --from-on --to-on",
    ),
    (
        "pipeline",
        "live bookings with balances and every blocking gap; exits 1",
        h.cmd_pipeline,
        "--from-on --to-on --as-of",
    ),
)


def add_banquet_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    add_spec_group(
        sub,
        name="banquet",
        help_text="weddings and banquets: spaces, packages, bookings, deposits",
        dest="banquet_command",
        leaves=_LEAVES,
        vocab=vocab_banquet,
    )
