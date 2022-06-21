"""Handlers for facilities: buildings, systems, work, inspections.

Declared as data through the shared handler factories. Reports that
surface a problem (overdue services, work, or inspections, expiring
insurance, summary attention) exit 1 so scripts can gate on them.
"""

from __future__ import annotations

import argparse

from ridgeward import (
    building_systems,
    facilities,
    facility_contractors,
    facility_inspections,
    facility_reports,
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


cmd_add = hc.write(
    facilities.create_facility,
    positional=("code",),
    fields=("name kind", hc.ZONE, "status capacity opened_on", hc.NOTES),
)
cmd_list = hc.read(facilities.list_facilities, fields=("status kind", hc.ZONE, "search"))
cmd_show = hc.read(facilities.get_facility, positional=("code",))
cmd_status = hc.write(
    facilities.set_facility_status,
    positional=("code",),
    fields=("status", ("reason", "reason", hc.text_or_blank)),
)
cmd_update = hc.write(
    facilities.update_facility,
    positional=("code",),
    fields=("name capacity", hc.ZONE, "clear_zone notes"),
)
cmd_system_add = hc.write(
    building_systems.create_system,
    positional=("code",),
    fields=(
        ("facility_code", "facility"),
        "kind installed_on service_interval_days status",
        hc.NOTES,
    ),
)
cmd_system_list = hc.read(
    building_systems.list_systems,
    fields=(("facility_code", "facility"), "kind status as_of"),
)
cmd_system_show = hc.read(building_systems.get_system, positional=("code",), fields=("as_of",))
cmd_service_record = hc.write(
    building_systems.record_service,
    fields=(
        ("system_code", "system"),
        "on_date result",
        ("member_code", "member"),
        ("contractor_code", "contractor"),
        "cost_cents",
        hc.NOTES,
    ),
)
cmd_service_overdue = hc.read(
    building_systems.overdue_services,
    fields=("as_of", ("facility_code", "facility")),
    negative=hc.rows_negative,
)
cmd_work_add = hc.write(
    work_orders.create_work_order,
    positional=("code",),
    fields=(
        ("facility_code", "facility"),
        "title category priority",
        ("requested_by_code", "requested_by"),
        ("assigned_member_code", "assigned_member"),
        ("contractor_code", "contractor"),
        "opened_on due_on estimated_cost_cents",
        hc.NOTES,
    ),
)
cmd_work_list = hc.read(
    work_orders.list_work_orders,
    fields=(
        ("facility_code", "facility"),
        "status priority category",
        ("contractor_code", "contractor"),
        ("assigned_member_code", "assigned_member"),
        "as_of",
    ),
)
cmd_work_show = hc.read(work_orders.get_work_order, positional=("code",), fields=("as_of",))
cmd_work_advance = hc.write(
    work_orders.advance_work_order,
    positional=("code",),
    fields=(
        "status",
        ("blocked_reason", "blocked_reason", hc.text_or_blank),
        "actual_cost_cents",
        ("completion_note", "completion_note", hc.text_or_blank),
        "completed_on",
    ),
)
cmd_work_overdue = hc.read(
    work_orders.overdue_work_orders,
    fields=("as_of", ("facility_code", "facility")),
    negative=hc.rows_negative,
)
cmd_work_aging = hc.read(
    work_orders.aging_report, fields=("as_of",), negative=hc.key_negative("overdue_count")
)
cmd_inspection_record = hc.write(
    facility_inspections.record_inspection,
    positional=("code",),
    fields=(
        ("facility_code", "facility"),
        ("inspector_code", "inspector"),
        "on_date kind result findings_count next_due_on",
        hc.NOTES,
    ),
)
cmd_inspection_list = hc.read(
    facility_inspections.list_inspections,
    fields=(("facility_code", "facility"), "kind result from_on to_on as_of"),
)
cmd_inspection_overdue = hc.read(
    facility_inspections.overdue_inspections,
    fields=("as_of", ("facility_code", "facility")),
    negative=hc.rows_negative,
)
cmd_contractor_add = hc.write(
    facility_contractors.create_contractor,
    positional=("code",),
    fields=(
        "name trade insurance_expires_on",
        ("email", "email", hc.text_or_blank),
        ("phone", "phone", hc.text_or_blank),
        "status",
        hc.NOTES,
    ),
)
cmd_contractor_list = hc.read(
    facility_contractors.list_contractors, fields=("status trade as_of search",)
)
cmd_contractor_expiring = hc.read(
    facility_contractors.expiring_insurance,
    fields=("as_of within_days",),
    negative=hc.rows_negative,
)
cmd_summary = hc.read(
    facility_reports.facility_summary,
    fields=("as_of from_on to_on",),
    negative=_summary_negative,
)
cmd_spend = hc.read(facility_reports.spend_report, fields=("from_on to_on as_of",))
cmd_contractor_workload = hc.read(
    facility_reports.contractor_workload,
    fields=("from_on to_on as_of",),
    negative=_workload_negative,
)
