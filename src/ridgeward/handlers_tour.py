"""Handlers for guided tour and snowcat tour commands.

Declared as data through the shared handler factories; only the
composed departure and booking detail views stay explicit. Problem
reports answer negative: a summary or occupancy window with holds,
unsigned waivers, outstanding kit, or serious incidents, a
guide-load window with an overloaded guide, a revenue window that
refunded anything, an outstanding-only equipment list that found
kit still out, and an incident list carrying a serious entry.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_common as hc
from ridgeward import (
    tour_booking_status,
    tour_bookings,
    tour_departure_create,
    tour_departure_status,
    tour_departures,
    tour_equipment_returns,
    tour_field,
    tour_incidents,
    tour_occupancy,
    tour_products,
    tour_reports,
)
from ridgeward.config import Settings
from ridgeward.store import Store

cmd_product_add = hc.write(
    tour_products.create_product,
    fields=("code name kind duration_minutes capacity price_cents min_age ability_level", hc.NOTES),
)
cmd_product_list = hc.read(tour_products.list_products, fields=("kind status search",))
cmd_product_update = hc.write(
    tour_products.update_product,
    positional="code",
    fields=("name duration_minutes capacity price_cents min_age ability_level status notes",),
)
cmd_departure_add = hc.write(
    tour_departure_create.create_departure,
    fields=(
        "code",
        ("product_code", "product"),
        ("guide_code", "guide"),
        "starts_at",
        ("vehicle_code", "vehicle"),
        hc.NOTES,
    ),
)
cmd_departure_list = hc.read(
    tour_departures.list_departures,
    fields=(
        ("product_code", "product"),
        ("guide_code", "guide"),
        "kind status from_on to_on search",
    ),
)
cmd_departure_status = hc.write(
    tour_departure_status.set_departure_status, positional="code status", fields=("reason",)
)
cmd_booking_add = hc.write(
    tour_bookings.create_booking,
    fields=(
        "code",
        ("departure_code", "departure"),
        ("guest_name", "guest"),
        "party_size ability_level youngest_age waiver_signed",
        hc.blank("contact"),
        hc.NOTES,
    ),
)
cmd_booking_list = hc.read(
    tour_bookings.list_bookings,
    fields=(("departure_code", "departure"), "status from_on to_on search"),
)
cmd_booking_cancel = hc.write(
    tour_booking_status.cancel_booking, positional="code", fields=("reason at",)
)
cmd_booking_waiver = hc.write(tour_booking_status.sign_waiver, positional="code", fields=("at",))
cmd_booking_check_in = hc.write(
    tour_booking_status.check_in_booking, positional="code", fields=("at",)
)
cmd_booking_no_show = hc.write(
    tour_booking_status.no_show_booking, positional="code", fields=("reason at",)
)
cmd_equipment_issue = hc.write(
    tour_field.issue_equipment,
    fields=(("booking_code", "booking"), "beacon shovel probe at", hc.NOTES),
)
cmd_equipment_return = hc.write(
    tour_equipment_returns.return_equipment,
    fields=(
        ("booking_code", "booking"),
        "beacon_returned shovel_returned probe_returned beacon_lost shovel_lost probe_lost at",
    ),
)
cmd_equipment_list = hc.read(
    tour_field.list_equipment,
    fields=(("departure_code", "departure"), "status outstanding_only"),
    negative=hc.flag_rows_negative("outstanding_only"),
)
cmd_incident_add = hc.write(
    tour_incidents.create_incident,
    fields=(
        "code",
        ("departure_code", "departure"),
        "kind severity description occurred_at guests_affected turnaround_minutes",
        hc.NOTES,
    ),
)


def _serious_incidents(payload: object, _args: argparse.Namespace) -> bool:
    return isinstance(payload, list) and any(
        isinstance(row, dict) and row.get("severity") in ("serious", "critical") for row in payload
    )


cmd_incident_list = hc.read(
    tour_incidents.list_incidents,
    fields=(("departure_code", "departure"), "kind severity from_on to_on"),
    negative=_serious_incidents,
)
cmd_summary = hc.attention_read(tour_reports.summary, "as_of")
cmd_revenue = hc.read(
    tour_reports.revenue,
    fields=(("grouping", "by"), "from_on to_on"),
    negative=hc.key_negative("refunds_total"),
)
cmd_occupancy = hc.attention_read(tour_occupancy.occupancy, "from_on to_on")
cmd_guide_load = hc.read(
    tour_occupancy.guide_load, fields=("from_on to_on",), negative=hc.key_negative("overloaded")
)


cmd_product_show = hc.detail(
    tour_products.get_product, ("departures", tour_departures.list_departures, "product_code")
)


cmd_departure_show = hc.detail(
    tour_departures.get_departure,
    ("bookings", tour_bookings.list_bookings, "departure_code"),
    ("equipment", tour_field.list_equipment, "departure_code"),
    ("incidents", tour_incidents.list_incidents, "departure_code"),
)


def cmd_booking_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    booking = tour_bookings.get_booking(store.conn, args.code)
    issues = tour_field.list_equipment(store.conn, departure_code=str(booking["departure_code"]))
    booking["equipment"] = [issue for issue in issues if issue["booking_code"] == booking["code"]]
    return booking, 0
