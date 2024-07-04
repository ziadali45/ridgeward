"""Handlers for incident command, helicopter, and permit operations."""

from __future__ import annotations

import argparse

from ridgeward import (
    command,
    command_objectives,
    command_orders,
    command_periods,
    command_roles,
    heli,
    heli_flight_create,
    heli_flights,
    heli_legs,
)
from ridgeward import handlers_common as hc
from ridgeward.config import Settings
from ridgeward.handlers_common import Result
from ridgeward.store import Store

cmd_post_add = hc.write(
    command.create_post,
    fields=("code", ("incident_code", "incident"), "name", hc.blank("location"), hc.NOTES),
)
cmd_post_list = hc.read(command.list_posts, fields=("status", ("incident_code", "incident")))
cmd_post_show = hc.read(command.get_post, positional="code")
cmd_post_status = hc.write(command.set_post_status, positional="code status")
cmd_role_assign = hc.write(
    command_roles.assign_role,
    fields=(("post_code", "post"), "role", ("member_code", "member"), hc.blank("agency"), hc.NOTES),
)
cmd_role_relieve = hc.write(command_roles.relieve_role, fields=(("post_code", "post"), "role"))
cmd_role_list = hc.read(command_roles.list_roles, positional="post", fields=("include_relieved",))
cmd_period_add = hc.write(
    command_periods.add_period, fields=(("post_code", "post"), "starts_at ends_at")
)
cmd_period_status = hc.write(
    command_periods.set_period_status, fields=(("post_code", "post"), "number status")
)
cmd_period_list = hc.read(command_periods.list_periods, positional="post")
cmd_objective_add = hc.write(
    command_objectives.add_objective,
    fields=(("post_code", "post"), ("number", "period"), "text priority"),
)
cmd_objective_status = hc.write(
    command_objectives.set_objective_status, fields=("objective_id status",)
)


def cmd_objective_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    objectives = command_objectives.list_objectives(
        store.conn, args.post, args.period, status=args.status
    )
    return objectives, 1 if any(o["status"] == "open" for o in objectives) else 0


cmd_order_add = hc.write(
    command_orders.create_order,
    fields=(
        "code",
        ("post_code", "post"),
        "kind description quantity priority needed_by",
        hc.NOTES,
    ),
)
cmd_order_advance = hc.write(command_orders.advance_order, fields=("code status",))


def cmd_order_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    orders = command_orders.list_orders(
        store.conn, post_code=args.post, status=args.status, kind=args.kind
    )
    open_orders = [o for o in orders if o["status"] in ("requested", "approved", "ordered")]
    return orders, 1 if open_orders else 0


def cmd_command_summary(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    summary = command_orders.command_summary(store.conn)
    open_orders = summary["open_orders_by_priority"]
    return summary, 1 if isinstance(open_orders, dict) and open_orders else 0


cmd_lz_add = hc.write(
    heli.create_landing_zone,
    fields=("code name", ("zone_code", "zone"), "elevation_m surface max_weight_kg", hc.NOTES),
)
cmd_lz_list = hc.read(heli.list_landing_zones, fields=("status",))
cmd_lz_show = hc.read(heli.get_landing_zone, positional="code")
cmd_lz_status = hc.write(heli.set_landing_zone_status, positional="code status")
cmd_flight_add = hc.write(
    heli_flight_create.create_flight,
    fields=(
        "code kind",
        ("incident_code", "incident"),
        "priority patient_count pickup_lz dropoff_lz aircraft_weight_kg "
        "wind_kph visibility_m ceiling_m",
        hc.NOTES,
    ),
)


def cmd_flight_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    flights = heli.list_flights(store.conn, status=args.status, kind=args.kind)
    open_flights = [f for f in flights if f["status"] in ("requested", "approved", "launched")]
    return flights, 1 if open_flights else 0


cmd_flight_show = hc.read(heli.get_flight, positional="code")
cmd_flight_advance = hc.write(
    heli_flights.advance_flight, fields=("code status", hc.blank("reason"))
)
cmd_leg_add = hc.write(
    heli_legs.add_leg,
    fields=(("flight_code", "flight"), "kind started_at ended_at load_kg", hc.NOTES),
)
cmd_leg_close = hc.write(heli_legs.close_leg, fields=(("flight_code", "flight"), "ended_at"))
cmd_leg_list = hc.read(heli_legs.list_legs, positional="flight")


def cmd_heli_summary(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    summary = heli_flights.heli_summary(store.conn)
    flights = summary["flights_by_status"]
    open_count = 0
    if isinstance(flights, dict):
        open_count = sum(
            int(flights.get(status, 0)) for status in ("requested", "approved", "launched")
        )
    return summary, 1 if open_count else 0
