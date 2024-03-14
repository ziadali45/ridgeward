"""Handlers for facilities: buildings, systems, work, inspections.

Declared as data through the shared handler factories. Reports that
surface a problem (overdue services, work, or inspections, expiring
insurance, summary attention) exit 1 so scripts can gate on them.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable

from ridgeward import (
    building_systems,
    facilities,
    facility_contractors,
    facility_inspections,
    facility_reports,
    facility_updates,
    work_order_aging,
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


def _blank(name: str) -> tuple[str, str, Callable[[object], object]]:
    return (name, name, hc.text_or_blank)


cmd_add = hc.write(
    facilities.create_facility,
    positional=CODE,
    fields=("name kind", hc.ZONE, "status capacity opened_on", hc.NOTES),
)
cmd_list = hc.read(facilities.list_facilities, fields=("status kind", hc.ZONE, "search"))
cmd_show = hc.read(facilities.facility_detail, positional=CODE, fields=("as_of",))
cmd_status = hc.write(
    facility_updates.set_facility_status, positional=CODE, fields=("status", _blank("reason"))
)
cmd_update = hc.write(
    facility_updates.update_facility,
    positional=CODE,
    fields=("name capacity", hc.ZONE, "clear_zone notes"),
)
cmd_system_add = hc.write(
    building_systems.create_system,
    positional=CODE,
    fields=(FACILITY, "kind installed_on service_interval_days status", hc.NOTES),
)
cmd_system_list = hc.read(building_systems.list_systems, fields=(FACILITY, "kind status as_of"))
cmd_system_show = hc.read(building_systems.get_system, positional=CODE, fields=("as_of",))
cmd_service_record = hc.write(
    building_systems.record_service,
    fields=(
        ("system_code", "system"),
        "on_date result",
        ("member_code", "member"),
        CONTRACTOR,
        "cost_cents",
        hc.NOTES,
    ),
)
cmd_service_overdue = hc.read(
    building_systems.overdue_services, fields=OVERDUE_FIELDS, negative=hc.rows_negative
)
cmd_work_add = hc.write(
    work_orders.create_work_order,
    positional=CODE,
    fields=(
        FACILITY,
        "title category priority",
        ("requested_by_code", "requested_by"),
        ("assigned_member_code", "assigned_member"),
        CONTRACTOR,
        "opened_on due_on estimated_cost_cents",
        hc.NOTES,
    ),
)
cmd_work_list = hc.read(
    work_orders.list_work_orders,
    fields=(
        FACILITY,
        "status priority category",
        CONTRACTOR,
        ("assigned_member_code", "assigned_member"),
        "as_of",
    ),
)
cmd_work_show = hc.read(work_orders.get_work_order, positional=CODE, fields=("as_of",))
cmd_work_advance = hc.write(
    work_orders.advance_work_order,
    positional=CODE,
    fields=(
        "status",
        _blank("blocked_reason"),
        "actual_cost_cents",
        _blank("completion_note"),
        "completed_on",
    ),
)
cmd_work_overdue = hc.read(
    work_order_aging.overdue_work_orders, fields=OVERDUE_FIELDS, negative=hc.rows_negative
)
cmd_work_aging = hc.read(
    work_order_aging.aging_report, fields=("as_of",), negative=hc.key_negative("overdue_count")
)
cmd_inspection_record = hc.write(
    facility_inspections.record_inspection,
    positional=CODE,
    fields=(
        FACILITY,
        ("inspector_code", "inspector"),
        "on_date kind result findings_count next_due_on",
        hc.NOTES,
    ),
)
cmd_inspection_list = hc.read(
    facility_inspections.list_inspections, fields=(FACILITY, "kind result from_on to_on as_of")
)
cmd_inspection_overdue = hc.read(
    facility_inspections.overdue_inspections, fields=OVERDUE_FIELDS, negative=hc.rows_negative
)
cmd_contractor_add = hc.write(
    facility_contractors.create_contractor,
    positional=CODE,
    fields=(
        "name trade insurance_expires_on",
        _blank("email"),
        _blank("phone"),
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
    facility_reports.facility_summary, fields=("as_of from_on to_on",), negative=_summary_negative
)
cmd_spend = hc.read(facility_reports.spend_report, fields=("from_on to_on as_of",))
cmd_contractor_workload = hc.read(
    facility_reports.contractor_workload,
    fields=("from_on to_on as_of",),
    negative=_workload_negative,
)
