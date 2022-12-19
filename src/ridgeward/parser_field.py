"""Argument definitions for field operations command groups."""

from __future__ import annotations

import argparse

from ridgeward import handlers_billing, handlers_field, handlers_ground, parser_fleet, vocab


def add_weather_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    weather = sub.add_parser("weather", help="weather stations, readings, and alerts")
    w_sub = weather.add_subparsers(dest="weather_command", required=True)

    station_add = w_sub.add_parser("station-add", help="add a weather station")
    station_add.add_argument("code")
    station_add.add_argument("--name", required=True)
    station_add.add_argument("--zone")
    station_add.add_argument("--elevation-m", type=int)
    station_add.add_argument("--status", default="active", choices=vocab.STATION_STATUSES)
    station_add.add_argument("--installed-on")
    station_add.add_argument("--notes")
    station_add.set_defaults(handler=handlers_field.cmd_station_add)

    station_list = w_sub.add_parser("station-list", help="list weather stations")
    station_list.add_argument("--status", choices=vocab.STATION_STATUSES)
    station_list.add_argument("--zone")
    station_list.set_defaults(handler=handlers_field.cmd_station_list)

    station_show = w_sub.add_parser("station-show", help="show one weather station")
    station_show.add_argument("code")
    station_show.set_defaults(handler=handlers_field.cmd_station_show)

    station_status = w_sub.add_parser("station-status", help="change a station status")
    station_status.add_argument("code")
    station_status.add_argument("status", choices=vocab.STATION_STATUSES)
    station_status.set_defaults(handler=handlers_field.cmd_station_status)

    reading_add = w_sub.add_parser("reading-add", help="record a station reading")
    reading_add.add_argument("--station", required=True)
    reading_add.add_argument("--at")
    reading_add.add_argument("--temperature-c", type=int)
    reading_add.add_argument("--wind-kph", type=int)
    reading_add.add_argument("--gust-kph", type=int)
    reading_add.add_argument("--humidity-pct", type=int)
    reading_add.add_argument("--pressure-hpa", type=int)
    reading_add.add_argument("--snow-depth-cm", type=int)
    reading_add.add_argument("--new-snow-cm", type=int)
    reading_add.add_argument("--battery-pct", type=int)
    reading_add.set_defaults(handler=handlers_field.cmd_reading_add)

    reading_list = w_sub.add_parser("reading-list", help="list station readings")
    reading_list.add_argument("--station")
    reading_list.add_argument("--limit", type=int, default=200)
    reading_list.set_defaults(handler=handlers_field.cmd_reading_list)

    reading_latest = w_sub.add_parser("reading-latest", help="newest reading per station")
    reading_latest.set_defaults(handler=handlers_field.cmd_reading_latest)

    alert_list = w_sub.add_parser("alert-list", help="list threshold alerts")
    alert_list.add_argument("--status", choices=vocab.ALERT_STATUSES)
    alert_list.add_argument("--severity", choices=vocab.ALERT_SEVERITIES)
    alert_list.add_argument("--station")
    alert_list.set_defaults(handler=handlers_field.cmd_alert_list)

    alert_ack = w_sub.add_parser("alert-ack", help="acknowledge an alert")
    alert_ack.add_argument("alert_id", type=int)
    alert_ack.set_defaults(handler=handlers_field.cmd_alert_ack)

    alert_resolve = w_sub.add_parser("alert-resolve", help="resolve an alert")
    alert_resolve.add_argument("alert_id", type=int)
    alert_resolve.set_defaults(handler=handlers_field.cmd_alert_resolve)

    summary = w_sub.add_parser("summary", help="telemetry summary")
    summary.set_defaults(handler=handlers_field.cmd_telemetry_summary)


def add_snowpack_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    snowpack = sub.add_parser("snowpack", help="snow pits, layers, and stability tests")
    s_sub = snowpack.add_subparsers(dest="snowpack_command", required=True)

    pit_add = s_sub.add_parser("pit-add", help="record a snow pit")
    pit_add.add_argument("code")
    pit_add.add_argument("--aspect", required=True, choices=vocab.ASPECTS)
    pit_add.add_argument("--slope-degrees", type=int, required=True)
    pit_add.add_argument("--total-depth-cm", type=int, required=True)
    pit_add.add_argument("--at")
    pit_add.add_argument("--zone")
    pit_add.add_argument("--observer")
    pit_add.add_argument("--elevation-m", type=int)
    pit_add.add_argument("--notes")
    pit_add.set_defaults(handler=handlers_field.cmd_pit_add)

    pit_list = s_sub.add_parser("pit-list", help="list snow pits")
    pit_list.add_argument("--zone")
    pit_list.add_argument("--aspect", choices=vocab.ASPECTS)
    pit_list.set_defaults(handler=handlers_field.cmd_pit_list)

    pit_show = s_sub.add_parser("pit-show", help="show a pit with layers and tests")
    pit_show.add_argument("code")
    pit_show.set_defaults(handler=handlers_field.cmd_pit_show)

    layer_add = s_sub.add_parser("layer-add", help="add a snow layer to a pit")
    layer_add.add_argument("--pit", required=True)
    layer_add.add_argument("--depth-top-cm", type=int, required=True)
    layer_add.add_argument("--thickness-cm", type=int, required=True)
    layer_add.add_argument("--hardness", required=True, choices=vocab.LAYER_HARDNESS)
    layer_add.add_argument("--grain-type", required=True, choices=vocab.GRAIN_TYPES)
    layer_add.add_argument("--temperature-c", type=int)
    layer_add.add_argument("--notes")
    layer_add.set_defaults(handler=handlers_field.cmd_layer_add)

    layer_list = s_sub.add_parser("layer-list", help="list pit layers by depth")
    layer_list.add_argument("--pit", required=True)
    layer_list.set_defaults(handler=handlers_field.cmd_layer_list)

    test_add = s_sub.add_parser("test-add", help="record a stability test")
    test_add.add_argument("--pit", required=True)
    test_add.add_argument("--kind", required=True, choices=vocab.STABILITY_TEST_KINDS)
    test_add.add_argument("--result", required=True, choices=vocab.STABILITY_RESULTS)
    test_add.add_argument("--score", type=int)
    test_add.add_argument("--fracture-depth-cm", type=int)
    test_add.add_argument("--notes")
    test_add.set_defaults(handler=handlers_field.cmd_stability_add)

    test_list = s_sub.add_parser("test-list", help="list stability tests")
    test_list.add_argument("--pit", required=True)
    test_list.set_defaults(handler=handlers_field.cmd_stability_list)

    summary = s_sub.add_parser("summary", help="pit profile summary")
    summary.add_argument("--pit", required=True)
    summary.set_defaults(handler=handlers_field.cmd_pit_summary)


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


def add_radio_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    radio = sub.add_parser("radio", help="radio channels, log, and checks")
    r_sub = radio.add_subparsers(dest="radio_command", required=True)

    channel_add = r_sub.add_parser("channel-add", help="add a radio channel")
    channel_add.add_argument("code")
    channel_add.add_argument("--name", required=True)
    channel_add.add_argument("--frequency", required=True)
    channel_add.add_argument("--purpose", default="patrol", choices=vocab.CHANNEL_PURPOSES)
    channel_add.add_argument("--status", default="active", choices=vocab.CHANNEL_STATUSES)
    channel_add.add_argument("--notes")
    channel_add.set_defaults(handler=handlers_ground.cmd_channel_add)

    channel_list = r_sub.add_parser("channel-list", help="list radio channels")
    channel_list.add_argument("--status", choices=vocab.CHANNEL_STATUSES)
    channel_list.add_argument("--purpose", choices=vocab.CHANNEL_PURPOSES)
    channel_list.set_defaults(handler=handlers_ground.cmd_channel_list)

    channel_status = r_sub.add_parser("channel-status", help="change a channel status")
    channel_status.add_argument("code")
    channel_status.add_argument("status", choices=vocab.CHANNEL_STATUSES)
    channel_status.set_defaults(handler=handlers_ground.cmd_channel_status)

    log_add = r_sub.add_parser("log-add", help="log a radio transmission")
    log_add.add_argument("--channel", required=True)
    log_add.add_argument("--from-call", required=True)
    log_add.add_argument("--to-call", required=True)
    log_add.add_argument("--message", required=True)
    log_add.add_argument("--kind", default="routine", choices=vocab.RADIO_LOG_KINDS)
    log_add.add_argument("--incident")
    log_add.add_argument("--at")
    log_add.set_defaults(handler=handlers_ground.cmd_radio_log_add)

    log_list = r_sub.add_parser("log-list", help="list radio traffic")
    log_list.add_argument("--channel")
    log_list.add_argument("--incident")
    log_list.add_argument("--kind", choices=vocab.RADIO_LOG_KINDS)
    log_list.add_argument("--limit", type=int, default=200)
    log_list.set_defaults(handler=handlers_ground.cmd_radio_log_list)

    check_add = r_sub.add_parser("check-add", help="record a member radio check")
    check_add.add_argument("--channel", required=True)
    check_add.add_argument("--member", required=True)
    check_add.add_argument("--result", required=True, choices=vocab.RADIO_CHECK_RESULTS)
    check_add.add_argument("--location")
    check_add.add_argument("--at")
    check_add.set_defaults(handler=handlers_ground.cmd_radio_check_add)

    check_list = r_sub.add_parser("check-list", help="list radio checks")
    check_list.add_argument("--member")
    check_list.add_argument("--result", choices=vocab.RADIO_CHECK_RESULTS)
    check_list.set_defaults(handler=handlers_ground.cmd_radio_check_list)

    summary = r_sub.add_parser("summary", help="radio traffic summary")
    summary.add_argument("--stale-hours", type=int, default=12)
    summary.set_defaults(handler=handlers_ground.cmd_radio_summary)


def add_billing_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    billing = sub.add_parser("billing", help="rate cards, invoices, and payments")
    b_sub = billing.add_subparsers(dest="billing_command", required=True)

    rate_add = b_sub.add_parser("rate-add", help="add a rate card")
    rate_add.add_argument("code")
    rate_add.add_argument("--service", required=True, choices=vocab.BILLABLE_SERVICES)
    rate_add.add_argument("--unit", required=True, choices=vocab.RATE_UNITS)
    rate_add.add_argument("--rate-cents", type=int, required=True)
    rate_add.add_argument("--effective-from", required=True)
    rate_add.add_argument("--notes")
    rate_add.set_defaults(handler=handlers_billing.cmd_rate_add)

    rate_list = b_sub.add_parser("rate-list", help="list rate cards")
    rate_list.add_argument("--service", choices=vocab.BILLABLE_SERVICES)
    rate_list.set_defaults(handler=handlers_billing.cmd_rate_list)

    rate_current = b_sub.add_parser("rate-current", help="rate in force on a date")
    rate_current.add_argument("--service", required=True, choices=vocab.BILLABLE_SERVICES)
    rate_current.add_argument("--on", required=True)
    rate_current.set_defaults(handler=handlers_billing.cmd_rate_current)

    invoice_add = b_sub.add_parser("invoice-add", help="create a draft invoice")
    invoice_add.add_argument("code")
    invoice_add.add_argument("--payer", required=True)
    invoice_add.add_argument("--incident")
    invoice_add.add_argument("--payer-email")
    invoice_add.add_argument("--notes")
    invoice_add.set_defaults(handler=handlers_billing.cmd_invoice_add)

    invoice_show = b_sub.add_parser("invoice-show", help="show an invoice with lines")
    invoice_show.add_argument("code")
    invoice_show.set_defaults(handler=handlers_billing.cmd_invoice_show)

    invoice_list = b_sub.add_parser("invoice-list", help="list invoices")
    invoice_list.add_argument("--status", choices=vocab.INVOICE_STATUSES)
    invoice_list.add_argument("--overdue-only", action="store_true")
    invoice_list.set_defaults(handler=handlers_billing.cmd_invoice_list)

    line_add = b_sub.add_parser("line-add", help="add a line to a draft invoice")
    line_add.add_argument("--invoice", required=True)
    line_add.add_argument("--service", required=True, choices=vocab.BILLABLE_SERVICES)
    line_add.add_argument("--description", required=True)
    line_add.add_argument("--quantity", type=int, default=1)
    line_add.add_argument("--unit-rate-cents", type=int)
    line_add.add_argument("--rate-card")
    line_add.set_defaults(handler=handlers_billing.cmd_invoice_line_add)

    issue = b_sub.add_parser("invoice-issue", help="issue a draft invoice")
    issue.add_argument("code")
    issue.add_argument("--issued-on")
    issue.add_argument("--due-days", type=int, default=30)
    issue.set_defaults(handler=handlers_billing.cmd_invoice_issue)

    void = b_sub.add_parser("invoice-void", help="void an unpaid invoice")
    void.add_argument("code")
    void.set_defaults(handler=handlers_billing.cmd_invoice_void)

    pay = b_sub.add_parser("invoice-pay", help="record an invoice payment")
    pay.add_argument("--invoice", required=True)
    pay.add_argument("--amount-cents", type=int, required=True)
    pay.add_argument("--method", required=True, choices=vocab.PAYMENT_METHODS)
    pay.add_argument("--paid-at")
    pay.add_argument("--reference")
    pay.set_defaults(handler=handlers_billing.cmd_invoice_pay)

    summary = b_sub.add_parser("summary", help="billing summary")
    summary.set_defaults(handler=handlers_billing.cmd_billing_summary)
