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
    tour_bookings,
    tour_departures,
    tour_field,
    tour_products,
    tour_reports,
)
from ridgeward.config import Settings
from ridgeward.store import Store

cmd_product_add = hc.write(
    tour_products.create_product,
    fields=(
        "code name kind duration_minutes capacity price_cents min_age ability_level",
        hc.NOTES,
    ),
)
cmd_product_list = hc.read(tour_products.list_products, fields=("kind status search",))
cmd_product_update = hc.write(
    tour_products.update_product,
    positional=("code",),
    fields=("name duration_minutes capacity price_cents min_age ability_level status notes",),
)
cmd_departure_add = hc.write(
    tour_departures.create_departure,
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
    tour_departures.set_departure_status, positional=("code", "status"), fields=("reason",)
)
cmd_booking_add = hc.write(
    tour_bookings.create_booking,
    fields=(
        "code",
        ("departure_code", "departure"),
        ("guest_name", "guest"),
        "party_size ability_level youngest_age waiver_signed",
        ("contact", "contact", hc.text_or_blank),
        hc.NOTES,
    ),
)
cmd_booking_list = hc.read(
    tour_bookings.list_bookings,
    fields=(("departure_code", "departure"), "status from_on to_on search"),
)
cmd_booking_cancel = hc.write(
    tour_bookings.cancel_booking, positional=("code",), fields=("reason at",)
)
cmd_booking_waiver = hc.write(tour_bookings.sign_waiver, positional=("code",), fields=("at",))
cmd_booking_check_in = hc.write(
    tour_bookings.check_in_booking, positional=("code",), fields=("at",)
)
cmd_booking_no_show = hc.write(
    tour_bookings.no_show_booking, positional=("code",), fields=("reason at",)
)
cmd_equipment_issue = hc.write(
    tour_field.issue_equipment,
    fields=(("booking_code", "booking"), "beacon shovel probe at", hc.NOTES),
)
cmd_equipment_return = hc.write(
    tour_field.return_equipment,
    fields=(
        ("booking_code", "booking"),
        "beacon_returned shovel_returned probe_returned",
        "beacon_lost shovel_lost probe_lost at",
    ),
)
cmd_equipment_list = hc.read(
    tour_field.list_equipment,
    fields=(("departure_code", "departure"), "status outstanding_only"),
    negative=hc.flag_rows_negative("outstanding_only"),
)
cmd_incident_add = hc.write(
    tour_field.create_incident,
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
    tour_field.list_incidents,
    fields=(("departure_code", "departure"), "kind severity from_on to_on"),
    negative=_serious_incidents,
)
cmd_summary = hc.read(
    tour_reports.summary, fields=("as_of",), negative=hc.key_negative("attention")
)
cmd_revenue = hc.read(
    tour_reports.revenue,
    fields=("by from_on to_on",),
    negative=hc.key_negative("refunds_total"),
)
cmd_occupancy = hc.read(
    tour_reports.occupancy,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)
cmd_guide_load = hc.read(
    tour_reports.guide_load,
    fields=("from_on to_on",),
    negative=hc.key_negative("overloaded"),
)


def cmd_product_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    product = tour_products.get_product(store.conn, args.code)
    product["departures"] = tour_departures.list_departures(store.conn, product_code=args.code)
    return product, 0


def cmd_departure_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    departure = tour_departures.get_departure(store.conn, args.code)
    departure["bookings"] = tour_bookings.list_bookings(store.conn, departure_code=args.code)
    departure["equipment"] = tour_field.list_equipment(store.conn, departure_code=args.code)
    departure["incidents"] = tour_field.list_incidents(store.conn, departure_code=args.code)
    return departure, 0


def cmd_booking_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    booking = tour_bookings.get_booking(store.conn, args.code)
    issues = tour_field.list_equipment(store.conn, departure_code=str(booking["departure_code"]))
    booking["equipment"] = [issue for issue in issues if issue["booking_code"] == booking["code"]]
    return booking, 0
