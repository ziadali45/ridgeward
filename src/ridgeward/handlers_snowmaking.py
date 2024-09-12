"""Handlers for snowmaking commands.

Declared as data through the shared handler factories; only the
composed detail views stay explicit. Low-source and window reports
answer negative (exit 1) when they find something to act on.
"""

from __future__ import annotations

from ridgeward import handlers_common as hc
from ridgeward import (
    snow_guns,
    snow_production,
    snow_reports,
    snow_run_lifecycle,
    snow_run_planning,
    snow_runs,
    snow_service,
    snow_service_advance,
    snow_source_adjustments,
    snow_sources,
    snow_summary_report,
    snow_windows,
)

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
cmd_gun_status = hc.write(snow_guns.set_gun_status, positional="code status")
cmd_gun_update = hc.write(
    snow_guns.update_gun, positional="code", fields=("name rated_flow_lpm notes",)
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
    snow_source_adjustments.adjust_source,
    positional="code",
    fields=("kind litres reason at",),
)
cmd_window_add = hc.write(
    snow_windows.create_window,
    fields=("code starts_at ends_at wet_bulb_c_x10 wind_kmh", hc.NOTES),
)
cmd_window_list = hc.read(snow_windows.list_windows, fields=("verdict from_on to_on",))
cmd_window_report = hc.attention_read(snow_windows.window_report, "as_of")


cmd_gun_show = hc.detail(
    snow_guns.get_gun,
    ("runs", snow_runs.list_runs, "gun_code"),
    ("service_tasks", snow_service.list_service, "gun_code"),
)


cmd_source_show = hc.detail(
    snow_sources.get_source, ("adjustments", snow_source_adjustments.list_adjustments, None)
)


cmd_run_plan = hc.write(
    snow_run_planning.plan_run,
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
cmd_run_start = hc.write(snow_run_lifecycle.start_run, positional="code", fields=("at",))
cmd_run_complete = hc.write(
    snow_production.complete_run,
    positional="code",
    fields=("ended_at wet_bulb_c_x10 water_litres energy_kwh_x10 snow_depth_cm",),
)
cmd_run_cancel = hc.write(snow_run_lifecycle.cancel_run, positional="code")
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
cmd_run_show = hc.read(snow_runs.get_run, positional="code")

cmd_service_add = hc.write(
    snow_service.create_service,
    fields=(
        "code",
        ("gun_code", "gun"),
        "title due_on priority",
        ("assigned_member_code", "assigned"),
        "opened_on",
        hc.NOTES,
    ),
)
cmd_service_list = hc.read(
    snow_service.list_service,
    fields=(
        "status priority",
        ("gun_code", "gun"),
        ("assigned_member_code", "assigned"),
        "overdue_only as_of search",
    ),
    negative=hc.flag_rows_negative("overdue_only"),
)
cmd_service_advance = hc.write(
    snow_service_advance.advance_service, positional="code status", fields=("on",)
)
cmd_service_overdue = hc.read(
    snow_service.overdue_service, fields=("as_of",), negative=hc.rows_negative
)
cmd_production = hc.read(snow_reports.production, fields=("by from_on to_on",))
cmd_season = hc.read(snow_reports.season, fields=("from_on to_on",))
cmd_utilization = hc.read(snow_reports.utilization, fields=("from_on to_on",))
cmd_summary = hc.attention_read(snow_summary_report.summary, "as_of")
