"""Handlers for incident command, helicopter, and permit operations."""

from __future__ import annotations

import argparse

from ridgeward import command, command_orders, command_periods, heli, heli_legs
from ridgeward.config import Settings
from ridgeward.handlers_common import Result, actor
from ridgeward.store import Store


def cmd_post_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    post = command.create_post(
        store,
        actor(settings),
        code=args.code,
        incident_code=args.incident,
        name=args.name,
        location=args.location or "",
        notes=args.notes or "",
    )
    return post, 0


def cmd_post_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return command.list_posts(store.conn, status=args.status, incident_code=args.incident), 0


def cmd_post_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return command.get_post(store.conn, args.code), 0


def cmd_post_status(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return command.set_post_status(store, actor(settings), args.code, args.status), 0


def cmd_role_assign(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    role = command.assign_role(
        store,
        actor(settings),
        post_code=args.post,
        role=args.role,
        member_code=args.member,
        agency=args.agency or "",
        notes=args.notes or "",
    )
    return role, 0


def cmd_role_relieve(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return command.relieve_role(store, actor(settings), post_code=args.post, role=args.role), 0


def cmd_role_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    roles = command.list_roles(store.conn, args.post, include_relieved=args.include_relieved)
    return roles, 0


def cmd_period_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    period = command_periods.add_period(
        store,
        actor(settings),
        post_code=args.post,
        starts_at=args.starts_at,
        ends_at=args.ends_at,
    )
    return period, 0


def cmd_period_status(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    period = command_periods.set_period_status(
        store, actor(settings), post_code=args.post, number=args.number, status=args.status
    )
    return period, 0


def cmd_period_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return command_periods.list_periods(store.conn, args.post), 0


def cmd_objective_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    objective = command_periods.add_objective(
        store,
        actor(settings),
        post_code=args.post,
        number=args.period,
        text=args.text,
        priority=args.priority,
    )
    return objective, 0


def cmd_objective_status(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    objective = command_periods.set_objective_status(
        store, actor(settings), objective_id=args.objective_id, status=args.status
    )
    return objective, 0


def cmd_objective_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    objectives = command_periods.list_objectives(
        store.conn, args.post, args.period, status=args.status
    )
    return objectives, 1 if any(o["status"] == "open" for o in objectives) else 0


def cmd_order_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    order = command_orders.create_order(
        store,
        actor(settings),
        code=args.code,
        post_code=args.post,
        kind=args.kind,
        description=args.description,
        quantity=args.quantity,
        priority=args.priority,
        needed_by=args.needed_by,
        notes=args.notes or "",
    )
    return order, 0


def cmd_order_advance(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return command_orders.advance_order(
        store, actor(settings), code=args.code, status=args.status
    ), 0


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


def cmd_lz_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    landing_zone = heli.create_landing_zone(
        store,
        actor(settings),
        code=args.code,
        name=args.name,
        zone_code=args.zone,
        elevation_m=args.elevation_m,
        surface=args.surface,
        max_weight_kg=args.max_weight_kg,
        notes=args.notes or "",
    )
    return landing_zone, 0


def cmd_lz_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return heli.list_landing_zones(store.conn, status=args.status), 0


def cmd_lz_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return heli.get_landing_zone(store.conn, args.code), 0


def cmd_lz_status(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return heli.set_landing_zone_status(store, actor(settings), args.code, args.status), 0


def cmd_flight_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    flight = heli.create_flight(
        store,
        actor(settings),
        code=args.code,
        kind=args.kind,
        incident_code=args.incident,
        priority=args.priority,
        patient_count=args.patient_count,
        pickup_lz=args.pickup_lz,
        dropoff_lz=args.dropoff_lz,
        aircraft_weight_kg=args.aircraft_weight_kg,
        wind_kph=args.wind_kph,
        visibility_m=args.visibility_m,
        ceiling_m=args.ceiling_m,
        notes=args.notes or "",
    )
    return flight, 0


def cmd_flight_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    flights = heli.list_flights(store.conn, status=args.status, kind=args.kind)
    open_flights = [f for f in flights if f["status"] in ("requested", "approved", "launched")]
    return flights, 1 if open_flights else 0


def cmd_flight_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return heli.get_flight(store.conn, args.code), 0


def cmd_flight_advance(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    flight = heli.advance_flight(
        store,
        actor(settings),
        code=args.code,
        status=args.status,
        reason=args.reason or "",
    )
    return flight, 0


def cmd_leg_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    leg = heli_legs.add_leg(
        store,
        actor(settings),
        flight_code=args.flight,
        kind=args.kind,
        started_at=args.started_at,
        ended_at=args.ended_at,
        load_kg=args.load_kg,
        notes=args.notes or "",
    )
    return leg, 0


def cmd_leg_close(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    leg = heli_legs.close_leg(
        store, actor(settings), flight_code=args.flight, ended_at=args.ended_at
    )
    return leg, 0


def cmd_leg_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return heli_legs.list_legs(store.conn, args.flight), 0


def cmd_heli_summary(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    summary = heli.heli_summary(store.conn)
    flights = summary["flights_by_status"]
    open_count = 0
    if isinstance(flights, dict):
        open_count = sum(
            int(flights.get(status, 0)) for status in ("requested", "approved", "launched")
        )
    return summary, 1 if open_count else 0
