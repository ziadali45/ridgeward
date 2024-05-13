"""Argument definitions for field operations command groups."""

from __future__ import annotations

import argparse

from ridgeward import handlers_ground, parser_fleet, vocab


def add_fleet_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    fleet = sub.add_parser("fleet", help="snowcats, vehicles, maintenance, and fuel")
    f_sub = fleet.add_subparsers(dest="fleet_command", required=True)

    vehicle_add = f_sub.add_parser("vehicle-add", help="add a vehicle")
    vehicle_add.add_argument("code")
    vehicle_add.add_argument("--name", required=True)
    vehicle_add.add_argument("--kind", required=True, choices=vocab.VEHICLE_KINDS)
    vehicle_add.add_argument("--status", default="in_service", choices=vocab.VEHICLE_STATUSES)
    vehicle_add.add_argument("--odometer-km", type=int, default=0)
    vehicle_add.add_argument("--engine-hours", type=int, default=0)
    vehicle_add.add_argument("--acquired-on")
    vehicle_add.add_argument("--notes")
    vehicle_add.set_defaults(handler=handlers_ground.cmd_vehicle_add)

    vehicle_list = f_sub.add_parser("vehicle-list", help="list vehicles")
    vehicle_list.add_argument("--status", choices=vocab.VEHICLE_STATUSES)
    vehicle_list.add_argument("--kind", choices=vocab.VEHICLE_KINDS)
    vehicle_list.set_defaults(handler=handlers_ground.cmd_vehicle_list)

    vehicle_show = f_sub.add_parser("vehicle-show", help="show one vehicle")
    vehicle_show.add_argument("code")
    vehicle_show.set_defaults(handler=handlers_ground.cmd_vehicle_show)

    vehicle_status = f_sub.add_parser("vehicle-status", help="change a vehicle status")
    vehicle_status.add_argument("code")
    vehicle_status.add_argument("status", choices=vocab.VEHICLE_STATUSES)
    vehicle_status.set_defaults(handler=handlers_ground.cmd_vehicle_status)

    schedule = f_sub.add_parser("maintenance-schedule", help="schedule maintenance")
    schedule.add_argument("--vehicle", required=True)
    schedule.add_argument("--kind", required=True, choices=vocab.MAINTENANCE_KINDS)
    schedule.add_argument("--due-on")
    schedule.add_argument("--due-odometer-km", type=int)
    schedule.add_argument("--vendor")
    schedule.add_argument("--notes")
    schedule.set_defaults(handler=handlers_ground.cmd_maintenance_schedule)

    complete = f_sub.add_parser("maintenance-complete", help="complete maintenance")
    complete.add_argument("maintenance_id", type=int)
    complete.add_argument("--cost-cents", type=int, required=True)
    complete.add_argument("--completed-on")
    complete.add_argument("--odometer-km", type=int)
    complete.set_defaults(handler=handlers_ground.cmd_maintenance_complete)

    maint_list = f_sub.add_parser("maintenance-list", help="list maintenance records")
    maint_list.add_argument("--vehicle")
    maint_list.add_argument("--status", choices=vocab.MAINTENANCE_STATUSES)
    maint_list.set_defaults(handler=handlers_ground.cmd_maintenance_list)

    due = f_sub.add_parser("maintenance-due", help="maintenance due soon or overdue")
    due.add_argument("--within-days", type=int, default=14)
    due.set_defaults(handler=handlers_ground.cmd_maintenance_due)

    fuel = f_sub.add_parser("fuel-log", help="log a fuel purchase")
    fuel.add_argument("--vehicle", required=True)
    fuel.add_argument("--litres-tenths", type=int, required=True)
    fuel.add_argument("--odometer-km", type=int, required=True)
    fuel.add_argument("--cost-cents", type=int, required=True)
    fuel.add_argument("--at")
    fuel.add_argument("--engine-hours", type=int)
    fuel.set_defaults(handler=handlers_ground.cmd_fuel_log)

    summary = f_sub.add_parser("summary", help="fleet summary")
    summary.set_defaults(handler=handlers_ground.cmd_fleet_summary)
    parser_fleet.add_fleet_workshop_commands(f_sub)


def add_grooming_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    grooming = sub.add_parser("grooming", help="trail grooming runs and plans")
    g_sub = grooming.add_subparsers(dest="grooming_command", required=True)

    run_add = g_sub.add_parser("run-add", help="plan a grooming run")
    run_add.add_argument("code")
    run_add.add_argument("--zone", required=True)
    run_add.add_argument("--planned-start", required=True)
    run_add.add_argument("--vehicle")
    run_add.add_argument("--operator")
    run_add.add_argument("--pattern", default="corduroy", choices=vocab.GROOMING_PATTERNS)
    run_add.add_argument("--notes")
    run_add.set_defaults(handler=handlers_ground.cmd_grooming_add)

    run_list = g_sub.add_parser("run-list", help="list grooming runs")
    run_list.add_argument("--zone")
    run_list.add_argument("--status", choices=vocab.GROOMING_STATUSES)
    run_list.set_defaults(handler=handlers_ground.cmd_grooming_list)

    run_show = g_sub.add_parser("run-show", help="show one grooming run")
    run_show.add_argument("code")
    run_show.set_defaults(handler=handlers_ground.cmd_grooming_show)

    advance = g_sub.add_parser("run-advance", help="start, complete, or cancel a run")
    advance.add_argument("code")
    advance.add_argument("status", choices=vocab.GROOMING_STATUSES)
    advance.add_argument("--at")
    advance.add_argument("--pass-count", type=int)
    advance.add_argument("--fuel-litres-tenths", type=int)
    advance.set_defaults(handler=handlers_ground.cmd_grooming_advance)

    plan_set = g_sub.add_parser("plan-set", help="set a weekly grooming plan")
    plan_set.add_argument("--zone", required=True)
    plan_set.add_argument("--weekday", required=True, choices=vocab.WEEKDAYS)
    plan_set.add_argument("--target-time", required=True)
    plan_set.add_argument("--pattern", default="corduroy", choices=vocab.GROOMING_PATTERNS)
    plan_set.add_argument("--priority", type=int, default=3)
    plan_set.set_defaults(handler=handlers_ground.cmd_grooming_plan_set)

    plan_list = g_sub.add_parser("plan-list", help="list grooming plans")
    plan_list.add_argument("--weekday", choices=vocab.WEEKDAYS)
    plan_list.set_defaults(handler=handlers_ground.cmd_grooming_plan_list)

    summary = g_sub.add_parser("summary", help="grooming summary")
    summary.set_defaults(handler=handlers_ground.cmd_grooming_summary)
