"""Weather and snowpack command groups.

Split from parser_field: stations, readings, alerts, pits,
layers, and stability tests are the mountain-conditions
surface; fleet and grooming stay in parser_field.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_field, vocab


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
