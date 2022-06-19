"""Handlers for snowmaking commands.

Declared as data through the shared handler factories; only the
composed detail views stay explicit. Low-source and window reports
answer negative (exit 1) when they find something to act on.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_common as hc
from ridgeward import snow_guns, snow_sources, snow_windows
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
    return snow_guns.get_gun(store.conn, args.code), 0


def cmd_source_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    source = snow_sources.get_source(store.conn, args.code)
    source["adjustments"] = snow_sources.list_adjustments(store.conn, args.code)
    return source, 0
