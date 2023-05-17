"""Argument definitions for the lodge group.

Each leaf is one data row in the spec language shared with
the terrain parser: ``--flag!`` required, ``--flag:int``
typed, ``--flag:default:CHOICES`` a default plus a
vocab_lodge choice tuple, ``--flag:flag`` a boolean switch,
bare tokens positionals.
"""

from __future__ import annotations

import argparse
from typing import Any

from ridgeward import handlers_lodge as h
from ridgeward import vocab_lodge
from ridgeward.parser_terrain import add_spec_group

_LEAVES: tuple[tuple[str, str, Any, str], ...] = (
    (
        "property-add",
        "register a property; starts open",
        h.cmd_property_add,
        "code --name! --kind!:PROPERTY_KINDS --notes",
    ),
    (
        "property-list",
        "properties with room and reservation counts",
        h.cmd_property_list,
        "--kind:PROPERTY_KINDS --status:PROPERTY_STATUSES --search",
    ),
    (
        "property-update",
        "close, maintain, reopen, or retire a property",
        h.cmd_property_update,
        "code --name --status:PROPERTY_STATUSES --reason --notes",
    ),
    (
        "room-type-add",
        "register a room type: capacity, base rate, bed",
        h.cmd_room_type_add,
        "code --property! --name! --capacity!:int --base-rate-cents!:int "
        "--bed-kind!:BED_KINDS --notes",
    ),
    (
        "room-type-list",
        "room types with room, season, and booking counts",
        h.cmd_room_type_list,
        "--property --bed-kind:BED_KINDS --status:ROOM_TYPE_STATUSES --search",
    ),
    (
        "room-type-update",
        "resize, reprice, or retire; sold stays keep rates",
        h.cmd_room_type_update,
        "code --name --capacity:int --base-rate-cents:int --status:ROOM_TYPE_STATUSES "
        "--reason --notes",
    ),
    (
        "room-add",
        "register a room: floor and features; starts dirty",
        h.cmd_room_add,
        "code --property! --room-type! --floor!:int --features --notes",
    ),
    (
        "room-list",
        "rooms with task and stay counts",
        h.cmd_room_list,
        "--property --room-type --status:ROOM_STATUSES --floor:int --search",
    ),
    (
        "room-update",
        "dirty, maintain, shelve, or retire; ready is earned",
        h.cmd_room_update,
        "code --floor:int --features --status:ROOM_STATUSES --reason --notes",
    ),
    (
        "season-add",
        "rate season at exact bps; overlaps refused",
        h.cmd_season_add,
        "code --room-type! --name! --starts-on! --ends-on! --multiplier-bps!:int --notes",
    ),
    (
        "season-list",
        "rate seasons overlapping a window",
        h.cmd_season_list,
        "--room-type --from-on --to-on",
    ),
    (
        "reservation-add",
        "hold a stay: nightly rates and deposit snapshotted",
        h.cmd_reservation_add,
        "code --room-type! --guest! --check-in-on! --check-out-on! --party-size:int=1 "
        "--deposit-cents:int=0 --deposit-method:card:PAYMENT_METHODS --contact --notes",
    ),
    (
        "reservation-list",
        "reservations with folio totals",
        h.cmd_reservation_list,
        "--property --room-type --status:RESERVATION_STATUSES --from-on --to-on --search",
    ),
    (
        "reservation-show",
        "one reservation with folio charges and payments",
        h.cmd_reservation_show,
        "code",
    ),
    (
        "reservation-status",
        "confirm earned, cancel on tier, or no-show",
        h.cmd_reservation_status,
        "code status:RESERVATION_STATUSES --reason --at",
    ),
    (
        "reservation-checkin",
        "assign a ready room; early fee exact",
        h.cmd_reservation_checkin,
        "code --room! --at",
    ),
    (
        "reservation-checkout",
        "late fee, dirty room, turnover task raised",
        h.cmd_reservation_checkout,
        "code --at",
    ),
    (
        "housekeeping-add",
        "raise a cleaning task for a room",
        h.cmd_housekeeping_add,
        "code --room! --kind!:HOUSEKEEPING_KINDS --due-on "
        "--priority:normal:HOUSEKEEPING_PRIORITIES --assigned --estimated-minutes:int=30 "
        "--reservation --notes",
    ),
    (
        "housekeeping-list",
        "tasks; overdue-only exits 1 when any",
        h.cmd_housekeeping_list,
        "--room --kind:HOUSEKEEPING_KINDS --status:HOUSEKEEPING_STATUSES "
        "--priority:HOUSEKEEPING_PRIORITIES --assigned --from-on --to-on "
        "--overdue-only:flag --as-of",
    ),
    (
        "housekeeping-status",
        "start, clean, inspect earned, fail, or cancel",
        h.cmd_housekeeping_status,
        "code status:HOUSEKEEPING_STATUSES --reason --at --actual-minutes:int --assigned",
    ),
    (
        "charge-add",
        "ring a folio charge onto a live stay, exact cents",
        h.cmd_charge_add,
        "--reservation! --kind:other:MANUAL_CHARGE_KINDS --description! "
        "--quantity:int=1 --unit-cents!:int --notes",
    ),
    (
        "payment-add",
        "record deposit or folio money, exact cents",
        h.cmd_payment_add,
        "--reservation! --method!:PAYMENT_METHODS --amount-cents!:int --reference --notes",
    ),
    ("summary", "lodge day counts, rooms, tasks, deposits; exits 1", h.cmd_summary, "--as-of"),
    (
        "occupancy",
        "room-nights sold vs available per type; exits 1",
        h.cmd_occupancy,
        "--from-on --to-on",
    ),
    (
        "revenue",
        "revenue by property/room-type/day; exits 1 on refunds",
        h.cmd_revenue,
        "--by:room_type:REVENUE_GROUPINGS --from-on --to-on",
    ),
    (
        "housekeeping-report",
        "task load, minutes, overdue; exits 1",
        h.cmd_housekeeping_report,
        "--from-on --to-on --as-of",
    ),
)


def add_lodge_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    add_spec_group(
        sub,
        name="lodge",
        help_text="lodging: properties, rooms, reservations, housekeeping, folios",
        dest="lodge_command",
        leaves=_LEAVES,
        vocab=vocab_lodge,
    )
