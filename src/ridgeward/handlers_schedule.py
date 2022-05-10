"""Handlers for patrol scheduling inputs, plans, and plan reports."""

from __future__ import annotations

import argparse

from ridgeward import rest_rules, schedule_lifecycle, schedule_plan, scheduling
from ridgeward.config import Settings
from ridgeward.handlers_common import Result, actor
from ridgeward.store import Store


def cmd_requirement_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    requirement = scheduling.create_requirement(
        store,
        actor(settings),
        code=args.code,
        zone_code=args.zone,
        role=args.role,
        min_count=args.min_count,
        weekdays=args.weekdays,
        starts_on=args.starts_on,
        ends_on=args.ends_on,
        start_time=args.start_time,
        end_time=args.end_time,
        priority=args.priority,
        notes=args.notes or "",
    )
    return requirement, 0


def cmd_requirement_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rows = scheduling.list_requirements(
        store.conn, zone_code=args.zone, role=args.role, status=args.status, priority=args.priority
    )
    return rows, 0


def cmd_requirement_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return scheduling.show_requirement(store.conn, args.code), 0


def cmd_requirement_status(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return scheduling.set_requirement_status(store, actor(settings), args.code, args.status), 0


def cmd_availability_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    declaration = scheduling.add_availability(
        store,
        actor(settings),
        member_code=args.member,
        on_date=args.date,
        kind=args.kind,
        start_time=args.start_time,
        end_time=args.end_time,
        notes=args.notes or "",
    )
    return declaration, 0


def cmd_availability_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rows = scheduling.list_availability(
        store.conn, member_code=args.member, on_date=args.date, kind=args.kind
    )
    return rows, 0


def cmd_availability_remove(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return scheduling.remove_availability(store, actor(settings), args.id), 0


def cmd_rest_set(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rule = rest_rules.set_rest_rule(
        store,
        actor(settings),
        role=args.role,
        min_rest_hours=args.min_rest_hours,
        max_consecutive_days=args.max_consecutive_days,
        max_hours_7d=args.max_hours_7d,
    )
    return rule, 0


def cmd_rest_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return rest_rules.list_rest_rules(store.conn), 0


def cmd_plan_generate(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    plan = schedule_plan.generate_plan(
        store,
        actor(settings),
        code=args.code,
        starts_on=args.starts_on,
        ends_on=args.ends_on,
        notes=args.notes or "",
    )
    return plan, 1 if int(str(plan["unfilled"])) else 0


def cmd_plan_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return schedule_plan.list_plans(store.conn, status=args.status), 0


def cmd_plan_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    plan = schedule_plan.show_plan(store.conn, args.code)
    return plan, 1 if int(str(plan["unfilled"])) else 0


def cmd_plan_approve(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    plan = schedule_lifecycle.approve_plan(store, actor(settings), args.code, force=args.force)
    return plan, 1 if int(str(plan["unfilled"])) else 0


def cmd_plan_discard(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return schedule_lifecycle.discard_plan(store, actor(settings), args.code), 0


def cmd_plan_explain(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    explanation = schedule_lifecycle.explain_slot(
        store.conn, args.code, requirement_code=args.requirement, on_date=args.date
    )
    seats = explanation["seats"]
    unfilled = isinstance(seats, list) and any(
        isinstance(seat, dict) and seat.get("status") == "unfilled" for seat in seats
    )
    return explanation, 1 if unfilled else 0


def cmd_plan_fairness(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return schedule_lifecycle.fairness_report(store.conn, args.code), 0


def cmd_plan_coverage(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rows = schedule_lifecycle.coverage_report(store.conn, args.code)
    return rows, 1 if any(int(str(row["unfilled"])) for row in rows) else 0


def cmd_plan_gaps(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rows = schedule_lifecycle.gaps_report(store.conn, args.code)
    return rows, 1 if rows else 0
