"""Handlers for lodge commands.

Declared as data through the shared handler factories; only
the composed reservation detail view stays explicit. Problem
reports answer negative: a summary with overdue housekeeping,
rooms out of service, or no-shows; an occupancy window with a
sold-out room type; a revenue window that refunded anything;
a housekeeping window with overdue or inspection-waiting
tasks; and an overdue-only task list that found any.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_common as hc
from ridgeward import (
    lodge_catalog,
    lodge_folio,
    lodge_housekeeping,
    lodge_reports,
    lodge_reservations,
    lodge_rooms,
    lodge_stays,
)
from ridgeward.config import Settings
from ridgeward.store import Store

cmd_property_add = hc.write(lodge_catalog.create_property, fields=("code name kind", hc.NOTES))
cmd_property_list = hc.read(lodge_catalog.list_properties, fields=("kind status search",))
cmd_property_update = hc.write(
    lodge_catalog.update_property, positional="code", fields=("name status reason notes",)
)
cmd_room_type_add = hc.write(
    lodge_catalog.create_room_type,
    fields=(
        "code",
        ("property_code", "property"),
        "name capacity base_rate_cents bed_kind",
        hc.NOTES,
    ),
)
cmd_room_type_list = hc.read(
    lodge_catalog.list_room_types,
    fields=(("property_code", "property"), "bed_kind status search"),
)
cmd_room_type_update = hc.write(
    lodge_catalog.update_room_type,
    positional="code",
    fields=("name capacity base_rate_cents status reason notes",),
)
cmd_room_add = hc.write(
    lodge_rooms.create_room,
    fields=(
        "code",
        ("property_code", "property"),
        ("room_type_code", "room_type"),
        "floor",
        ("features", "features", hc.split_csv),
        hc.NOTES,
    ),
)
cmd_room_list = hc.read(
    lodge_rooms.list_rooms,
    fields=(("property_code", "property"), ("room_type_code", "room_type"), "status floor search"),
)
cmd_room_update = hc.write(
    lodge_rooms.update_room,
    positional="code",
    fields=(
        "floor status reason notes",
        (
            "features",
            "features",
            lambda value: hc.split_csv(value) if isinstance(value, str) else None,
        ),
    ),
)
cmd_season_add = hc.write(
    lodge_catalog.create_season,
    fields=(
        "code",
        ("room_type_code", "room_type"),
        "name starts_on ends_on multiplier_bps",
        hc.NOTES,
    ),
)
cmd_season_list = hc.read(
    lodge_catalog.list_seasons,
    fields=(("room_type_code", "room_type"), "from_on to_on"),
)
cmd_reservation_add = hc.write(
    lodge_reservations.create_reservation,
    fields=(
        "code",
        ("room_type_code", "room_type"),
        ("guest_name", "guest"),
        "check_in_on check_out_on party_size deposit_cents deposit_method",
        ("contact", "contact", hc.text_or_blank),
        hc.NOTES,
    ),
)
cmd_reservation_list = hc.read(
    lodge_reservations.list_reservations,
    fields=(
        ("property_code", "property"),
        ("room_type_code", "room_type"),
        "status from_on to_on search",
    ),
)
cmd_reservation_status = hc.write(
    lodge_reservations.set_reservation_status,
    positional="code status",
    fields=("reason at",),
)
cmd_reservation_checkin = hc.write(
    lodge_stays.check_in,
    positional="code",
    fields=(("room_code", "room"), "at"),
)
cmd_reservation_checkout = hc.write(lodge_stays.check_out, positional="code", fields=("at",))
cmd_housekeeping_add = hc.write(
    lodge_housekeeping.create_task,
    fields=(
        "code",
        ("room_code", "room"),
        "kind due_on priority",
        ("assigned_to", "assigned", hc.text_or_blank),
        "estimated_minutes",
        ("reservation_code", "reservation"),
        hc.NOTES,
    ),
)
cmd_housekeeping_list = hc.read(
    lodge_housekeeping.list_tasks,
    fields=(
        ("room_code", "room"),
        "kind status priority",
        ("assigned_to", "assigned"),
        "from_on to_on overdue_only as_of",
    ),
    negative=hc.flag_rows_negative("overdue_only"),
)
cmd_housekeeping_status = hc.write(
    lodge_housekeeping.set_task_status,
    positional="code status",
    fields=("reason at actual_minutes", ("assigned_to", "assigned")),
)
cmd_charge_add = hc.write(
    lodge_folio.add_charge,
    fields=(("reservation_code", "reservation"), "kind description quantity unit_cents", hc.NOTES),
)
cmd_payment_add = hc.write(
    lodge_folio.add_payment,
    fields=(
        ("reservation_code", "reservation"),
        "method amount_cents",
        ("reference", "reference", hc.text_or_blank),
        hc.NOTES,
    ),
)
cmd_summary = hc.read(
    lodge_reports.summary, fields=("as_of",), negative=hc.key_negative("attention")
)
cmd_occupancy = hc.read(
    lodge_reports.occupancy, fields=("from_on to_on",), negative=hc.key_negative("attention")
)
cmd_revenue = hc.read(
    lodge_reports.revenue,
    fields=(("grouping", "by"), "from_on to_on"),
    negative=hc.key_negative("refunds_total"),
)
cmd_housekeeping_report = hc.read(
    lodge_reports.housekeeping,
    fields=("from_on to_on as_of",),
    negative=hc.key_negative("attention"),
)


def cmd_reservation_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    reservation = lodge_reservations.reservation_view(store.conn, args.code)
    reservation["charges"] = lodge_folio.list_charges(store.conn, reservation_code=args.code)
    reservation["payments"] = lodge_folio.list_payments(store.conn, reservation_code=args.code)
    return reservation, 0
