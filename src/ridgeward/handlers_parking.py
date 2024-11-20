"""Handlers for parking and shuttle transport commands.

Declared as data through the shared handler factories; only the
composed lot detail view stays explicit. Problem reports answer
negative: a summary, occupancy, or shuttle report with attention
items, and a full-only lot list that found a full lot.
"""

from __future__ import annotations

from ridgeward import handlers_common as hc
from ridgeward import (
    parking_entries,
    parking_exit,
    parking_incident_resolution,
    parking_incidents,
    parking_lots,
    parking_permits,
    parking_refund,
    parking_reports,
    parking_revenue,
    parking_run_completion,
    parking_runs,
    parking_schedules,
    parking_shuttle,
    parking_shuttle_report,
)

cmd_lot_add = hc.write(
    parking_lots.create_lot,
    "code name",
    hc.ZONE,
    "capacity ev_spaces accessible_spaces status hourly_cents "
    "overstay_cents_per_hour lost_ticket_fee_cents grace_minutes max_stay_minutes",
    hc.NOTES,
)
cmd_lot_list = hc.read(
    parking_lots.list_lots,
    "status",
    hc.ZONE,
    "full_only search",
    negative=hc.flag_rows_negative("full_only"),
)
cmd_lot_update = hc.write(
    parking_lots.update_lot,
    "name capacity ev_spaces accessible_spaces status hourly_cents "
    "overstay_cents_per_hour lost_ticket_fee_cents grace_minutes "
    "max_stay_minutes notes",
    positional="code",
)
cmd_permit_add = hc.write(
    parking_permits.create_permit,
    "code kind plate",
    ("holder_name", "holder"),
    "valid_from valid_until price_cents",
    ("lot_code", "lot"),
    "sold_on",
    hc.NOTES,
)
cmd_permit_list = hc.read(
    parking_permits.list_permits,
    "kind status",
    ("lot_code", "lot"),
    "plate active_only as_of search",
)
cmd_permit_refund = hc.write(parking_refund.refund_permit, "refund_on reason", positional="code")
cmd_entry_add = hc.write(
    parking_entries.create_entry,
    "code",
    ("lot_code", "lot"),
    "plate space_kind entered_at",
    hc.NOTES,
)
cmd_entry_list = hc.read(
    parking_entries.list_entries,
    ("lot_code", "lot"),
    "status plate from_on to_on search",
)
cmd_entry_exit = hc.write(parking_exit.exit_entry, "exited_at lost_ticket", positional="code")
cmd_route_add = hc.write(
    parking_shuttle.create_route,
    "code name origin destination status",
    hc.NOTES,
)
cmd_route_list = hc.read(parking_shuttle.list_routes, "status search")
cmd_stop_add = hc.write(
    parking_shuttle.create_stop,
    "code",
    ("route_code", "route"),
    "name sequence minute_offset",
    ("lot_code", "lot"),
    hc.NOTES,
)
cmd_stop_list = hc.read(
    parking_shuttle.list_stops,
    ("route_code", "route"),
    ("lot_code", "lot"),
    "search",
)
cmd_schedule_add = hc.write(
    parking_schedules.create_schedule,
    "code",
    ("route_code", "route"),
    "day_kind first_minute last_minute headway_minutes",
    hc.NOTES,
)
cmd_run_add = hc.write(
    parking_runs.create_run,
    "code",
    ("route_code", "route"),
    ("driver_code", "driver"),
    "vehicle_code scheduled_start scheduled_end seats",
    hc.NOTES,
)
cmd_run_list = hc.read(
    parking_runs.list_runs,
    ("route_code", "route"),
    ("driver_code", "driver"),
    "status from_on to_on",
)
cmd_run_complete = hc.write(
    parking_run_completion.complete_run,
    "actual_start actual_end boarded alighted cancelled",
    positional="code",
)
cmd_incident_add = hc.write(
    parking_incidents.create_incident,
    "code",
    ("lot_code", "lot"),
    "kind description plate severity occurred_at",
    hc.NOTES,
)
cmd_incident_list = hc.read(
    parking_incidents.list_incidents,
    ("lot_code", "lot"),
    "status kind severity from_on to_on search",
)
cmd_incident_resolve = hc.write(
    parking_incident_resolution.resolve_incident,
    "outcome resolution resolved_at tow_company tow_fee_cents",
    positional="code",
)
cmd_summary = hc.attention_read(parking_reports.summary, "as_of")
cmd_occupancy = hc.attention_read(parking_reports.occupancy, ("lot_code", "lot"))
cmd_revenue = hc.read(parking_revenue.revenue, "by from_on to_on")
cmd_shuttle_report = hc.attention_read(
    parking_shuttle_report.shuttle_report, ("route_code", "route"), "from_on to_on"
)


cmd_lot_show = hc.detail(
    parking_lots.get_lot,
    ("permits", parking_permits.list_permits, "lot_code"),
    ("entries_inside", parking_entries.list_entries, ("lot_code", {"status": "inside"})),
    ("incidents_open", parking_incidents.list_incidents, ("lot_code", {"status": "open"})),
)
