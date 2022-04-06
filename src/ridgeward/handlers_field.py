"""Handlers for weather telemetry and snowpack."""

from __future__ import annotations

import argparse

from ridgeward import snowpack, telemetry, weather_alerts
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
