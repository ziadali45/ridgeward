"""Handlers for field operations: telemetry, snowpack, and later areas."""

from __future__ import annotations

import argparse

from ridgeward import billing, fleet, grooming, radio, snowpack, telemetry
from ridgeward.config import Settings
from ridgeward.handlers_common import Result, actor
from ridgeward.store import Store


def cmd_station_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    station = telemetry.create_station(
        store,
        actor(settings),
        code=args.code,
        name=args.name,
        zone_code=args.zone,
        elevation_m=args.elevation_m,
        status=args.status,
        installed_on=args.installed_on,
        notes=args.notes or "",
    )
    return station, 0


def cmd_station_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return telemetry.list_stations(store.conn, status=args.status, zone_code=args.zone), 0


def cmd_station_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return telemetry.get_station(store.conn, args.code), 0


def cmd_station_status(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return telemetry.set_station_status(store, actor(settings), args.code, args.status), 0


def cmd_reading_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    reading = telemetry.add_reading(
        store,
        actor(settings),
        station_code=args.station,
        recorded_at=args.at,
        temperature_c=args.temperature_c,
        wind_kph=args.wind_kph,
        gust_kph=args.gust_kph,
        humidity_pct=args.humidity_pct,
        pressure_hpa=args.pressure_hpa,
        snow_depth_cm=args.snow_depth_cm,
        new_snow_cm=args.new_snow_cm,
        battery_pct=args.battery_pct,
    )
    return reading, 1 if reading["alerts_raised"] else 0


def cmd_reading_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return telemetry.list_readings(store.conn, station_code=args.station, limit=args.limit), 0


def cmd_reading_latest(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return telemetry.latest_readings(store.conn), 0


def cmd_alert_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    alerts = telemetry.list_alerts(
        store.conn, status=args.status, severity=args.severity, station_code=args.station
    )
    return alerts, 1 if any(alert["status"] != "resolved" for alert in alerts) else 0


def cmd_alert_ack(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return telemetry.advance_alert(store, actor(settings), args.alert_id, "acknowledged"), 0


def cmd_alert_resolve(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return telemetry.advance_alert(store, actor(settings), args.alert_id, "resolved"), 0


def cmd_telemetry_summary(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    summary = telemetry.telemetry_summary(store.conn)
    open_alerts = summary["open_alerts_by_severity"]
    return summary, 1 if isinstance(open_alerts, dict) and open_alerts else 0


def cmd_pit_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    pit = snowpack.create_pit(
        store,
        actor(settings),
        code=args.code,
        aspect=args.aspect,
        slope_degrees=args.slope_degrees,
        total_depth_cm=args.total_depth_cm,
        dug_at=args.at,
        zone_code=args.zone,
        observer_code=args.observer,
        elevation_m=args.elevation_m,
        notes=args.notes or "",
    )
    return pit, 0


def cmd_pit_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return snowpack.list_pits(store.conn, zone_code=args.zone, aspect=args.aspect), 0


def cmd_pit_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    pit = snowpack.get_pit(store.conn, args.code)
    pit["layers"] = snowpack.list_layers(store.conn, args.code)
    pit["stability_tests"] = snowpack.list_stability_tests(store.conn, args.code)
    return pit, 0


def cmd_layer_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    layer = snowpack.add_layer(
        store,
        actor(settings),
        pit_code=args.pit,
        depth_top_cm=args.depth_top_cm,
        thickness_cm=args.thickness_cm,
        hardness=args.hardness,
        grain_type=args.grain_type,
        temperature_c=args.temperature_c,
        notes=args.notes or "",
    )
    return layer, 0


def cmd_layer_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return snowpack.list_layers(store.conn, args.pit), 0


def cmd_stability_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    test = snowpack.add_stability_test(
        store,
        actor(settings),
        pit_code=args.pit,
        kind=args.kind,
        result=args.result,
        score=args.score,
        fracture_depth_cm=args.fracture_depth_cm,
        notes=args.notes or "",
    )
    return test, 1 if test["result"] == "propagation" else 0


def cmd_stability_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return snowpack.list_stability_tests(store.conn, args.pit), 0


def cmd_pit_summary(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    summary = snowpack.pit_summary(store.conn, args.pit)
    return summary, 1 if summary["propagation_seen"] else 0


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


def cmd_rate_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    card = billing.create_rate_card(
        store,
        actor(settings),
        code=args.code,
        service=args.service,
        unit=args.unit,
        rate_cents=args.rate_cents,
        effective_from=args.effective_from,
        notes=args.notes or "",
    )
    return card, 0


def cmd_rate_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return billing.list_rate_cards(store.conn, service=args.service), 0


def cmd_rate_current(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return billing.current_rate(store.conn, args.service, args.on), 0


def cmd_invoice_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    invoice = billing.create_invoice(
        store,
        actor(settings),
        code=args.code,
        payer_name=args.payer,
        incident_code=args.incident,
        payer_email=args.payer_email or "",
        notes=args.notes or "",
    )
    return invoice, 0


def cmd_invoice_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    invoice = billing.get_invoice(store.conn, args.code)
    invoice["lines"] = billing.list_lines(store.conn, args.code)
    return invoice, 1 if invoice["overdue"] else 0


def cmd_invoice_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    invoices = billing.list_invoices(store.conn, status=args.status, overdue_only=args.overdue_only)
    return invoices, 1 if any(invoice["overdue"] for invoice in invoices) else 0


def cmd_invoice_line_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    line = billing.add_line(
        store,
        actor(settings),
        invoice_code=args.invoice,
        service=args.service,
        description=args.description,
        quantity=args.quantity,
        unit_rate_cents=args.unit_rate_cents,
        rate_card_code=args.rate_card,
    )
    return line, 0


def cmd_invoice_issue(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    invoice = billing.issue_invoice(
        store, actor(settings), args.code, issued_on=args.issued_on, due_days=args.due_days
    )
    return invoice, 0


def cmd_invoice_void(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return billing.void_invoice(store, actor(settings), args.code), 0


def cmd_invoice_pay(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    payment = billing.record_payment(
        store,
        actor(settings),
        invoice_code=args.invoice,
        amount_cents=args.amount_cents,
        method=args.method,
        paid_at=args.paid_at,
        reference=args.reference or "",
    )
    return payment, 0


def cmd_billing_summary(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    summary = billing.billing_summary(store.conn)
    return summary, 1 if summary["overdue_invoices"] else 0
