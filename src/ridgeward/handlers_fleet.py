"""Handlers for fleet workshop commands.

Declared as data through the shared handler factories; problem
reports answer negative: a service-due list with anything overdue
or due soon, an availability report with a vehicle held back, and
a cost report is a plain account. The base register handlers stay
in handlers_ground beside grooming and radio.
"""

from __future__ import annotations

from ridgeward import (
    fleet_assignments,
    fleet_availability,
    fleet_common,
    fleet_cost_report,
    fleet_inspection_complete,
    fleet_inspection_items,
    fleet_inspections,
    fleet_ops,
    fleet_reports,
    fleet_service,
    fleet_service_completion,
    fleet_service_list,
    fleet_wear,
    fleet_work,
    fleet_work_close,
    fleet_work_lines,
)
from ridgeward import handlers_common as hc

cmd_vehicle_reading = hc.write(
    fleet_common.record_reading,
    positional="code",
    fields=("odometer_km engine_hours",),
)

cmd_service_add = hc.write(
    fleet_service.create_schedule,
    fields=(
        "code",
        ("vehicle_code", "vehicle"),
        "kind interval_hours interval_km last_hours last_km last_on",
        hc.NOTES,
    ),
)
cmd_service_list = hc.read(
    fleet_service_list.list_schedules,
    fields=(("vehicle_code", "vehicle"), "kind status state"),
)

cmd_service_complete = hc.write(
    fleet_service_completion.complete_schedule,
    positional="code",
    fields=("cost_cents done_on odometer_km engine_hours", hc.NOTES),
)

cmd_service_due = hc.read(
    fleet_service_completion.service_due,
    fields=(("vehicle_code", "vehicle"),),
    negative=hc.rows_negative,
)

cmd_work_add = hc.write(
    fleet_work.create_work_order,
    fields=(
        "code",
        ("vehicle_code", "vehicle"),
        "fault priority opened_on",
        hc.NOTES,
    ),
)
cmd_work_list = hc.read(
    fleet_work.list_work_orders,
    fields=(("vehicle_code", "vehicle"), "status priority"),
)
cmd_work_show = hc.read(fleet_work.show_work_order, positional="code")

cmd_work_part_add = hc.write(
    fleet_work_lines.add_part, positional="code", fields=("name quantity unit_cents",)
)

cmd_work_labour_add = hc.write(
    fleet_work_lines.add_labour,
    positional="code",
    fields=(
        "minutes rate_cents_per_hour",
        ("member_code", "member"),
        hc.blank("mechanic"),
        "worked_on",
    ),
)

cmd_work_close = hc.write(
    fleet_work_close.close_work_order,
    positional="code",
    fields=("resolution none_parts none_labour closed_on",),
)

cmd_fuel_report = hc.read(
    fleet_reports.fuel_report,
    fields=(("vehicle_code", "vehicle"), "from_on to_on"),
)

cmd_inspection_add = hc.write(
    fleet_inspections.create_inspection,
    fields=(
        "code",
        ("vehicle_code", "vehicle"),
        ("inspector_code", "inspector"),
        "inspected_on odometer_km engine_hours",
        hc.NOTES,
    ),
)
cmd_inspection_item_add = hc.write(
    fleet_inspection_items.add_item,
    positional="code",
    fields=("item result severity", hc.NOTES),
)

cmd_inspection_list = hc.read(
    fleet_inspections.list_inspections,
    fields=(("vehicle_code", "vehicle"), "status result"),
)
cmd_inspection_complete = hc.write(fleet_inspection_complete.complete_inspection, positional="code")

cmd_wear_add = hc.write(
    fleet_wear.record_wear,
    fields=(
        ("vehicle_code", "vehicle"),
        "component position remaining_tenths_mm limit_tenths_mm measured_on "
        "odometer_km engine_hours",
        hc.NOTES,
    ),
)
cmd_wear_list = hc.read(
    fleet_wear.list_wear,
    fields=(("vehicle_code", "vehicle"), "component latest_only state"),
)

cmd_licence_add = hc.write(
    fleet_ops.create_licence,
    fields=(
        "code",
        ("member_code", "member"),
        "vehicle_kind licence_number issued_on expires_on",
        hc.NOTES,
    ),
)
cmd_licence_list = hc.read(
    fleet_ops.list_licences,
    fields=(("member_code", "member"), "vehicle_kind status"),
)

cmd_operator_assign = hc.write(
    fleet_assignments.assign_operator,
    fields=(
        "code",
        ("vehicle_code", "vehicle"),
        ("member_code", "member"),
        "starts_at ends_at",
        hc.blank("purpose"),
        hc.NOTES,
    ),
)
cmd_operator_list = hc.read(
    fleet_assignments.list_assignments,
    fields=(("vehicle_code", "vehicle"), ("member_code", "member"), "status on"),
)

cmd_availability = hc.attention_read(fleet_availability.availability_report, "kind")

cmd_cost_report = hc.read(
    fleet_cost_report.cost_report,
    fields=(("vehicle_code", "vehicle"), "from_on to_on"),
)
