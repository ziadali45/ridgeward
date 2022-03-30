"""Handlers for incident command, helicopter, and permit operations."""

from __future__ import annotations

import argparse

from ridgeward import command, command_orders, command_periods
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
