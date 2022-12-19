"""Handlers for ground operations: fleet, grooming, and radio."""

from __future__ import annotations

import argparse

from ridgeward import fleet, grooming, radio
from ridgeward.config import Settings
from ridgeward.handlers_common import Result, actor
from ridgeward.store import Store


def cmd_vehicle_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    vehicle = fleet.create_vehicle(
        store,
        actor(settings),
        code=args.code,
        name=args.name,
        kind=args.kind,
        status=args.status,
        odometer_km=args.odometer_km,
        engine_hours=args.engine_hours,
        acquired_on=args.acquired_on,
        notes=args.notes or "",
    )
    return vehicle, 0


def cmd_vehicle_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return fleet.list_vehicles(store.conn, status=args.status, kind=args.kind), 0


def cmd_vehicle_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return fleet.get_vehicle(store.conn, args.code), 0


def cmd_vehicle_status(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return fleet.set_vehicle_status(store, actor(settings), args.code, args.status), 0


def cmd_maintenance_schedule(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    record = fleet.schedule_maintenance(
        store,
        actor(settings),
        vehicle_code=args.vehicle,
        kind=args.kind,
        due_on=args.due_on,
        due_odometer_km=args.due_odometer_km,
        vendor=args.vendor or "",
        notes=args.notes or "",
    )
    return record, 0


def cmd_maintenance_complete(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    record = fleet.complete_maintenance(
        store,
        actor(settings),
        args.maintenance_id,
        cost_cents=args.cost_cents,
        completed_on=args.completed_on,
        odometer_km=args.odometer_km,
    )
    return record, 0


def cmd_maintenance_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return fleet.list_maintenance(store.conn, vehicle_code=args.vehicle, status=args.status), 0


def cmd_maintenance_due(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    due = fleet.maintenance_due(store.conn, within_days=args.within_days)
    return due, 1 if any(entry["overdue"] for entry in due) else 0


def cmd_fuel_log(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    entry = fleet.log_fuel(
        store,
        actor(settings),
        vehicle_code=args.vehicle,
        litres_tenths=args.litres_tenths,
        odometer_km=args.odometer_km,
        cost_cents=args.cost_cents,
        logged_at=args.at,
        engine_hours=args.engine_hours,
    )
    return entry, 0


def cmd_fleet_summary(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    summary = fleet.fleet_summary(store.conn)
    return summary, 1 if summary["due_now"] else 0


def cmd_grooming_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    run = grooming.create_run(
        store,
        actor(settings),
        code=args.code,
        zone_code=args.zone,
        planned_start=args.planned_start,
        vehicle_code=args.vehicle,
        operator_code=args.operator,
        pattern=args.pattern,
        notes=args.notes or "",
    )
    return run, 0


def cmd_grooming_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return grooming.list_runs(store.conn, zone_code=args.zone, status=args.status), 0


def cmd_grooming_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return grooming.get_run(store.conn, args.code), 0


def cmd_grooming_advance(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    run = grooming.advance_run(
        store,
        actor(settings),
        args.code,
        args.status,
        at=args.at,
        pass_count=args.pass_count,
        fuel_litres_tenths=args.fuel_litres_tenths,
    )
    return run, 0


def cmd_grooming_plan_set(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    plan = grooming.set_plan(
        store,
        actor(settings),
        zone_code=args.zone,
        weekday=args.weekday,
        target_time=args.target_time,
        pattern=args.pattern,
        priority=args.priority,
    )
    return plan, 0


def cmd_grooming_plan_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return grooming.list_plans(store.conn, weekday=args.weekday), 0


def cmd_grooming_summary(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    summary = grooming.grooming_summary(store.conn)
    return summary, 1 if summary["open_trails_not_groomed_48h"] else 0


def cmd_channel_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    channel = radio.create_channel(
        store,
        actor(settings),
        code=args.code,
        name=args.name,
        frequency=args.frequency,
        purpose=args.purpose,
        status=args.status,
        notes=args.notes or "",
    )
    return channel, 0


def cmd_channel_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return radio.list_channels(store.conn, status=args.status, purpose=args.purpose), 0


def cmd_channel_status(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return radio.set_channel_status(store, actor(settings), args.code, args.status), 0


def cmd_radio_log_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    entry = radio.log_message(
        store,
        actor(settings),
        channel_code=args.channel,
        from_call=args.from_call,
        to_call=args.to_call,
        message=args.message,
        kind=args.kind,
        incident_code=args.incident,
        logged_at=args.at,
        engine_hours=args.engine_hours,
    )
    return entry, 1 if entry["kind"] == "emergency" else 0


def cmd_radio_log_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    entries = radio.list_log(
        store.conn,
        channel_code=args.channel,
        incident_code=args.incident,
        kind=args.kind,
        limit=args.limit,
    )
    return entries, 0


def cmd_radio_check_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    check = radio.record_check(
        store,
        actor(settings),
        channel_code=args.channel,
        member_code=args.member,
        result=args.result,
        location=args.location or "",
        checked_at=args.at,
    )
    return check, 1 if check["result"] == "unreachable" else 0


def cmd_radio_check_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return radio.list_checks(store.conn, member_code=args.member, result=args.result), 0


def cmd_radio_summary(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    summary = radio.radio_summary(store.conn, stale_hours=args.stale_hours)
    return summary, 1 if summary["unreachable_members"] else 0
