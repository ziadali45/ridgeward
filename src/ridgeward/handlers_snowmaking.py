"""Handlers for snowmaking commands.

Declared as data through the shared handler factories; only the
composed detail views stay explicit. Low-source and window reports
answer negative (exit 1) when they find something to act on.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_common as hc
from ridgeward import snow_guns, snow_production, snow_runs, snow_sources, snow_windows
from ridgeward.config import Settings
from ridgeward.store import Store

cmd_gun_add = hc.write(
    snow_guns.create_gun,
    fields=(
        "code",
        ("zone_code", "zone"),
        "name kind rated_flow_lpm installed_on",
        hc.NOTES,
    ),
)
cmd_gun_list = hc.read(snow_guns.list_guns, fields=("status kind", hc.ZONE, "search"))
cmd_gun_status = hc.write(snow_guns.set_gun_status, positional=("code", "status"))
cmd_gun_update = hc.write(
    snow_guns.update_gun, positional=("code",), fields=("name rated_flow_lpm notes",)
)
cmd_source_add = hc.write(
    snow_sources.create_source,
    fields=(
        "code name capacity_litres level_litres refill_lpm low_level_pct",
        hc.NOTES,
    ),
)
cmd_source_list = hc.read(
    snow_sources.list_sources,
    fields=("low_only search",),
    negative=hc.flag_rows_negative("low_only"),
)
cmd_source_adjust = hc.write(
    snow_sources.adjust_source,
    positional=("code",),
    fields=("kind litres reason at",),
)
cmd_window_add = hc.write(
    snow_windows.create_window,
    fields=("code starts_at ends_at wet_bulb_c_x10 wind_kmh", hc.NOTES),
)
cmd_window_list = hc.read(snow_windows.list_windows, fields=("verdict from_on to_on",))
cmd_window_report = hc.read(
    snow_windows.window_report,
    fields=("as_of",),
    negative=hc.key_negative("attention"),
)


def cmd_gun_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    gun = snow_guns.get_gun(store.conn, args.code)
    gun["runs"] = snow_runs.list_runs(store.conn, gun_code=args.code)
    return gun, 0


def cmd_source_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    source = snow_sources.get_source(store.conn, args.code)
    source["adjustments"] = snow_sources.list_adjustments(store.conn, args.code)
    return source, 0


cmd_run_plan = hc.write(
    snow_runs.plan_run,
    fields=(
        "code",
        ("gun_code", "gun"),
        ("source_code", "source"),
        ("operator_code", "operator"),
        "starts_at ends_at",
        ("window_code", "window"),
        "planned_water_litres",
        hc.NOTES,
    ),
)
cmd_run_start = hc.write(snow_runs.start_run, positional=("code",), fields=("at",))
cmd_run_complete = hc.write(
    snow_production.complete_run,
    positional=("code",),
    fields=("ended_at wet_bulb_c_x10 water_litres energy_kwh_x10 snow_depth_cm",),
)
cmd_run_cancel = hc.write(snow_runs.cancel_run, positional=("code",))
cmd_run_record = hc.write(
    snow_production.record_run,
    fields=(
        "code",
        ("gun_code", "gun"),
        ("source_code", "source"),
        ("operator_code", "operator"),
        "started_at ended_at wet_bulb_c_x10 water_litres energy_kwh_x10 snow_depth_cm",
        hc.NOTES,
    ),
)
cmd_run_list = hc.read(
    snow_runs.list_runs,
    fields=(
        ("gun_code", "gun"),
        ("source_code", "source"),
        ("operator_code", "operator"),
        ("window_code", "window"),
        "status from_on to_on",
    ),
)
cmd_run_show = hc.read(snow_runs.get_run, positional=("code",))
