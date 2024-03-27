"""Handlers for ground operations: fleet, grooming, and radio."""

from __future__ import annotations

import argparse

from ridgeward import (
    fleet,
    fleet_fuel,
    fleet_maintenance,
    grooming,
    grooming_plans,
    radio,
    radio_checks,
)
from ridgeward import handlers_common as hc
from ridgeward.config import Settings
from ridgeward.handlers_common import Result
from ridgeward.store import Store

cmd_vehicle_add = hc.write(
    fleet.create_vehicle,
    fields=("code name kind status odometer_km engine_hours acquired_on", hc.NOTES),
)
cmd_vehicle_list = hc.read(fleet.list_vehicles, fields=("status kind",))
cmd_vehicle_show = hc.read(fleet.get_vehicle, positional="code")
cmd_vehicle_status = hc.write(fleet.set_vehicle_status, positional="code status")
cmd_maintenance_schedule = hc.write(
    fleet_maintenance.schedule_maintenance,
    fields=(
        ("vehicle_code", "vehicle"),
        "kind due_on due_odometer_km",
        hc.blank("vendor"),
        hc.NOTES,
    ),
)
cmd_maintenance_complete = hc.write(
    fleet_maintenance.complete_maintenance,
    positional="maintenance_id",
    fields=("cost_cents completed_on odometer_km",),
)
cmd_maintenance_list = hc.read(
    fleet_maintenance.list_maintenance, fields=(("vehicle_code", "vehicle"), "status")
)


def cmd_maintenance_due(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    due = fleet_maintenance.maintenance_due(store.conn, within_days=args.within_days)
    return due, 1 if any(entry["overdue"] for entry in due) else 0


cmd_fuel_log = hc.write(
    fleet_fuel.log_fuel,
    fields=(
        ("vehicle_code", "vehicle"),
        "litres_tenths odometer_km cost_cents",
        ("logged_at", "at"),
        "engine_hours",
    ),
)
cmd_fleet_summary = hc.read(fleet_fuel.fleet_summary, negative=hc.key_negative("due_now"))
cmd_grooming_add = hc.write(
    grooming.create_run,
    fields=(
        "code",
        ("zone_code", "zone"),
        "planned_start",
        ("vehicle_code", "vehicle"),
        ("operator_code", "operator"),
        "pattern",
        hc.NOTES,
    ),
)
cmd_grooming_list = hc.read(grooming.list_runs, fields=(("zone_code", "zone"), "status"))
cmd_grooming_show = hc.read(grooming.get_run, positional="code")
cmd_grooming_advance = hc.write(
    grooming.advance_run,
    positional="code status",
    fields=("at pass_count fuel_litres_tenths",),
)
cmd_grooming_plan_set = hc.write(
    grooming_plans.set_plan, fields=(("zone_code", "zone"), "weekday target_time pattern priority")
)
cmd_grooming_plan_list = hc.read(grooming_plans.list_plans, fields=("weekday",))
cmd_grooming_summary = hc.read(
    grooming_plans.grooming_summary, negative=hc.key_negative("open_trails_not_groomed_48h")
)
cmd_channel_add = hc.write(
    radio.create_channel, fields=("code name frequency purpose status", hc.NOTES)
)
cmd_channel_list = hc.read(radio.list_channels, fields=("status purpose",))
cmd_channel_status = hc.write(radio.set_channel_status, positional="code status")
cmd_radio_log_add = hc.write(
    radio.log_message,
    fields=(
        ("channel_code", "channel"),
        "from_call to_call message kind",
        ("incident_code", "incident"),
        ("logged_at", "at"),
    ),
    negative=hc.value_negative("kind", "emergency"),
)
cmd_radio_log_list = hc.read(
    radio.list_log,
    fields=(("channel_code", "channel"), ("incident_code", "incident"), "kind limit"),
)
cmd_radio_check_add = hc.write(
    radio_checks.record_check,
    fields=(
        ("channel_code", "channel"),
        ("member_code", "member"),
        "result",
        hc.blank("location"),
        ("checked_at", "at"),
    ),
    negative=hc.value_negative("result", "unreachable"),
)
cmd_radio_check_list = hc.read(radio.list_checks, fields=(("member_code", "member"), "result"))
cmd_radio_summary = hc.read(
    radio_checks.radio_summary,
    fields=("stale_hours",),
    negative=hc.key_negative("unreachable_members"),
)
