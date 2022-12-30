"""Handlers for weather telemetry and snowpack."""

from __future__ import annotations

import argparse

from ridgeward import handlers_common as hc
from ridgeward import snowpack, telemetry, weather_alerts
from ridgeward.config import Settings
from ridgeward.handlers_common import Result, actor
from ridgeward.store import Store

cmd_station_add = hc.write(
    telemetry.create_station,
    fields=("code name", ("zone_code", "zone"), "elevation_m status installed_on", hc.NOTES),
)
cmd_station_list = hc.read(telemetry.list_stations, fields=("status", ("zone_code", "zone")))
cmd_station_show = hc.read(telemetry.get_station, positional=("code",))
cmd_station_status = hc.write(telemetry.set_station_status, positional=("code", "status"))
cmd_reading_add = hc.write(
    telemetry.add_reading,
    fields=(
        ("station_code", "station"),
        ("recorded_at", "at"),
        "temperature_c wind_kph gust_kph humidity_pct pressure_hpa "
        "snow_depth_cm new_snow_cm battery_pct",
    ),
    negative=hc.key_negative("alerts_raised"),
)
cmd_reading_list = hc.read(telemetry.list_readings, fields=(("station_code", "station"), "limit"))
cmd_reading_latest = hc.read(telemetry.latest_readings)


def cmd_alert_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    alerts = weather_alerts.list_alerts(
        store.conn, status=args.status, severity=args.severity, station_code=args.station
    )
    return alerts, 1 if any(alert["status"] != "resolved" for alert in alerts) else 0


def cmd_alert_ack(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return weather_alerts.advance_alert(store, actor(settings), args.alert_id, "acknowledged"), 0


def cmd_alert_resolve(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return weather_alerts.advance_alert(store, actor(settings), args.alert_id, "resolved"), 0


def cmd_telemetry_summary(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    summary = weather_alerts.telemetry_summary(store.conn)
    open_alerts = summary["open_alerts_by_severity"]
    return summary, 1 if isinstance(open_alerts, dict) and open_alerts else 0


cmd_pit_add = hc.write(
    snowpack.create_pit,
    fields=(
        "code aspect slope_degrees total_depth_cm",
        ("dug_at", "at"),
        ("zone_code", "zone"),
        ("observer_code", "observer"),
        "elevation_m",
        hc.NOTES,
    ),
)
cmd_pit_list = hc.read(snowpack.list_pits, fields=(("zone_code", "zone"), "aspect"))


def cmd_pit_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    pit = snowpack.get_pit(store.conn, args.code)
    pit["layers"] = snowpack.list_layers(store.conn, args.code)
    pit["stability_tests"] = snowpack.list_stability_tests(store.conn, args.code)
    return pit, 0


cmd_layer_add = hc.write(
    snowpack.add_layer,
    fields=(
        ("pit_code", "pit"),
        "depth_top_cm thickness_cm hardness grain_type temperature_c",
        hc.NOTES,
    ),
)
cmd_layer_list = hc.read(snowpack.list_layers, positional=("pit",))
cmd_stability_add = hc.write(
    snowpack.add_stability_test,
    fields=(("pit_code", "pit"), "kind result score fracture_depth_cm", hc.NOTES),
    negative=hc.value_negative("result", "propagation"),
)
cmd_stability_list = hc.read(snowpack.list_stability_tests, positional=("pit",))
cmd_pit_summary = hc.read(
    snowpack.pit_summary, positional=("pit",), negative=hc.key_negative("propagation_seen")
)
