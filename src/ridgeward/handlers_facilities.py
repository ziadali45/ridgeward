"""Handlers for facilities: buildings, systems, work, inspections.

Declared as data through the shared handler factories. Reports that
surface a problem (overdue services, work, or inspections, expiring
insurance, summary attention) exit 1 so scripts can gate on them.
"""

from __future__ import annotations

import argparse

from ridgeward import (
    building_services,
    building_systems,
    facilities,
    facility_contractors,
    facility_inspections,
    facility_reports,
    facility_spend_report,
    facility_updates,
    facility_workload,
    work_order_aging,
    work_order_status,
    work_orders,
)
from ridgeward import handlers_common as hc


def _summary_negative(payload: object, _args: argparse.Namespace) -> bool:
    if isinstance(payload, dict):
        totals = payload.get("totals")
        if isinstance(totals, dict):
            return bool(totals.get("attention_count"))
    return False


def _workload_negative(payload: object, _args: argparse.Namespace) -> bool:
    return isinstance(payload, list) and any(
        isinstance(row, dict)
        and (
            bool(row.get("overdue_count"))
            or (row.get("insurance_expired") and row.get("open_count"))
        )
        for row in payload
    )


CODE = "code"
FACILITY = ("facility_code", "facility")
CONTRACTOR = ("contractor_code", "contractor")
OVERDUE_FIELDS = ("as_of", FACILITY)


cmd_add = hc.write(
    facilities.create_facility,
    "code name kind",
    hc.ZONE,
    "status capacity opened_on",
    hc.NOTES,
)
cmd_list = hc.read(facilities.list_facilities, "status kind", hc.ZONE, "search")
cmd_show = hc.read(facilities.facility_detail, "as_of", positional=CODE)
cmd_status = hc.write(
    facility_updates.set_facility_status,
    "status",
    hc.blank("reason"),
    positional=CODE,
)
cmd_update = hc.write(
    facility_updates.update_facility,
    "name capacity",
    hc.ZONE,
    "clear_zone notes",
    positional=CODE,
)
cmd_system_add = hc.write(
    building_systems.create_system,
    FACILITY,
    "kind installed_on service_interval_days status",
    hc.NOTES,
    positional=CODE,
)
cmd_system_list = hc.read(building_systems.list_systems, FACILITY, "kind status as_of")
cmd_system_show = hc.read(building_systems.get_system, "as_of", positional=CODE)
cmd_service_record = hc.write(
    building_services.record_service,
    ("system_code", "system"),
    "on_date result",
    ("member_code", "member"),
    CONTRACTOR,
    "cost_cents",
    hc.NOTES,
)
cmd_service_overdue = hc.read(
    building_services.overdue_services,
    *OVERDUE_FIELDS,
    negative=hc.rows_negative,
)
cmd_work_add = hc.write(
    work_orders.create_work_order,
    FACILITY,
    "title category priority",
    ("requested_by_code", "requested_by"),
    ("assigned_member_code", "assigned_member"),
    CONTRACTOR,
    "opened_on due_on estimated_cost_cents",
    hc.NOTES,
    positional=CODE,
)
cmd_work_list = hc.read(
    work_orders.list_work_orders,
    FACILITY,
    "status priority category",
    CONTRACTOR,
    ("assigned_member_code", "assigned_member"),
    "as_of",
)
cmd_work_show = hc.read(work_orders.get_work_order, "as_of", positional=CODE)
cmd_work_advance = hc.write(
    work_order_status.advance_work_order,
    "status",
    hc.blank("blocked_reason"),
    "actual_cost_cents",
    hc.blank("completion_note"),
    "completed_on",
    positional=CODE,
)
cmd_work_overdue = hc.read(
    work_order_aging.overdue_work_orders,
    *OVERDUE_FIELDS,
    negative=hc.rows_negative,
)
cmd_work_aging = hc.read(
    work_order_aging.aging_report,
    "as_of",
    negative=hc.key_negative("overdue_count"),
)
cmd_inspection_record = hc.write(
    facility_inspections.record_inspection,
    FACILITY,
    ("inspector_code", "inspector"),
    "on_date kind result findings_count next_due_on",
    hc.NOTES,
    positional=CODE,
)
cmd_inspection_list = hc.read(
    facility_inspections.list_inspections,
    FACILITY,
    "kind result from_on to_on as_of",
)
cmd_inspection_overdue = hc.read(
    facility_inspections.overdue_inspections,
    *OVERDUE_FIELDS,
    negative=hc.rows_negative,
)
cmd_contractor_add = hc.write(
    facility_contractors.create_contractor,
    "name trade insurance_expires_on",
    hc.blank("email"),
    hc.blank("phone"),
    "status",
    hc.NOTES,
    positional=CODE,
)
cmd_contractor_list = hc.read(facility_contractors.list_contractors, "status trade as_of search")
cmd_contractor_expiring = hc.read(
    facility_contractors.expiring_insurance,
    "as_of within_days",
    negative=hc.rows_negative,
)
cmd_summary = hc.read(
    facility_reports.facility_summary,
    "as_of from_on to_on",
    negative=_summary_negative,
)
cmd_spend = hc.read(facility_spend_report.spend_report, "from_on to_on as_of")
cmd_contractor_workload = hc.read(
    facility_workload.contractor_workload,
    "from_on to_on as_of",
    negative=_workload_negative,
)
