"""Argument definitions for the facility group."""

from __future__ import annotations

import argparse

from ridgeward import handlers_facilities
from ridgeward import vocab_facilities as vocab


def add_facility_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    group = sub.add_parser("facility", help="base facilities, systems, work orders, inspections")
    g = group.add_subparsers(dest="facility_command", required=True)

    def leaf(name: str, help_text: str, handler: object) -> argparse.ArgumentParser:
        parser = g.add_parser(name, help=help_text)
        parser.set_defaults(handler=handler)
        return parser

    def window(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--from", dest="from_on")
        parser.add_argument("--to", dest="to_on")

    def as_of(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--as-of")

    add = leaf("add", "register a facility", handlers_facilities.cmd_add)
    add.add_argument("code")
    add.add_argument("--name", required=True)
    add.add_argument("--kind", required=True, choices=vocab.FACILITY_KINDS)
    add.add_argument("--zone")
    add.add_argument("--status", choices=vocab.FACILITY_STATUSES, default="open")
    add.add_argument("--capacity", type=int, default=0)
    add.add_argument("--opened-on")
    add.add_argument("--notes")

    listing = leaf("list", "list facilities", handlers_facilities.cmd_list)
    listing.add_argument("--status", choices=vocab.FACILITY_STATUSES)
    listing.add_argument("--kind", choices=vocab.FACILITY_KINDS)
    listing.add_argument("--zone")
    listing.add_argument("--search")

    show = leaf("show", "one facility", handlers_facilities.cmd_show)
    show.add_argument("code")

    status = leaf("status", "set facility status", handlers_facilities.cmd_status)
    status.add_argument("code")
    status.add_argument("status", choices=vocab.FACILITY_STATUSES)
    status.add_argument("--reason")

    update = leaf("update", "update facility details", handlers_facilities.cmd_update)
    update.add_argument("code")
    update.add_argument("--name")
    update.add_argument("--capacity", type=int)
    update.add_argument("--zone")
    update.add_argument("--clear-zone", action="store_true")
    update.add_argument("--notes")

    system_add = leaf(
        "system-add", "register a building system", handlers_facilities.cmd_system_add
    )
    system_add.add_argument("code")
    system_add.add_argument("--facility", required=True)
    system_add.add_argument("--kind", required=True, choices=vocab.SYSTEM_KINDS)
    system_add.add_argument("--installed-on", required=True)
    system_add.add_argument("--service-interval-days", type=int, required=True)
    system_add.add_argument("--status", choices=vocab.SYSTEM_STATUSES, default="operational")
    system_add.add_argument("--notes")

    system_list = leaf(
        "system-list", "list building systems with due dates", handlers_facilities.cmd_system_list
    )
    system_list.add_argument("--facility")
    system_list.add_argument("--kind", choices=vocab.SYSTEM_KINDS)
    system_list.add_argument("--status", choices=vocab.SYSTEM_STATUSES)
    as_of(system_list)

    system_show = leaf("system-show", "one building system", handlers_facilities.cmd_system_show)
    system_show.add_argument("code")
    as_of(system_show)

    service = leaf(
        "service-record",
        "record a system service; critical failure restricts",
        handlers_facilities.cmd_service_record,
    )
    service.add_argument("--system", required=True)
    service.add_argument("--on-date")
    service.add_argument("--result", required=True, choices=vocab.SERVICE_RESULTS)
    service.add_argument("--member")
    service.add_argument("--contractor")
    service.add_argument("--cost-cents", type=int, default=0)
    service.add_argument("--notes")

    service_overdue = leaf(
        "service-overdue",
        "systems past their service due date; exits 1",
        handlers_facilities.cmd_service_overdue,
    )
    service_overdue.add_argument("--facility")
    as_of(service_overdue)

    work_add = leaf("work-add", "open a work order", handlers_facilities.cmd_work_add)
    work_add.add_argument("code")
    work_add.add_argument("--facility", required=True)
    work_add.add_argument("--title", required=True)
    work_add.add_argument("--category", required=True, choices=vocab.WORK_CATEGORIES)
    work_add.add_argument("--priority", choices=vocab.WORK_PRIORITIES, default="normal")
    work_add.add_argument("--requested-by", required=True)
    work_add.add_argument("--assigned-member")
    work_add.add_argument("--contractor")
    work_add.add_argument("--opened-on")
    work_add.add_argument("--due-on", required=True)
    work_add.add_argument("--estimated-cost-cents", type=int, default=0)
    work_add.add_argument("--notes")

    work_list = leaf("work-list", "list work orders", handlers_facilities.cmd_work_list)
    work_list.add_argument("--facility")
    work_list.add_argument("--status", choices=vocab.WORK_STATUSES)
    work_list.add_argument("--priority", choices=vocab.WORK_PRIORITIES)
    work_list.add_argument("--category", choices=vocab.WORK_CATEGORIES)
    work_list.add_argument("--contractor")
    work_list.add_argument("--assigned-member")
    as_of(work_list)

    work_show = leaf("work-show", "one work order", handlers_facilities.cmd_work_show)
    work_show.add_argument("code")
    as_of(work_show)

    work_advance = leaf(
        "work-advance",
        "move a work order; blocked needs a reason, done needs cost and note",
        handlers_facilities.cmd_work_advance,
    )
    work_advance.add_argument("code")
    work_advance.add_argument("--status", required=True, choices=vocab.WORK_STATUSES)
    work_advance.add_argument("--blocked-reason")
    work_advance.add_argument("--actual-cost-cents", type=int)
    work_advance.add_argument("--completion-note")
    work_advance.add_argument("--completed-on")

    work_overdue = leaf(
        "work-overdue",
        "open work orders past due; exits 1",
        handlers_facilities.cmd_work_overdue,
    )
    work_overdue.add_argument("--facility")
    as_of(work_overdue)

    work_aging = leaf(
        "work-aging",
        "open work aging buckets; exits 1 when any overdue",
        handlers_facilities.cmd_work_aging,
    )
    as_of(work_aging)

    inspection = leaf(
        "inspection-record",
        "record an inspection; failed fire closes the facility",
        handlers_facilities.cmd_inspection_record,
    )
    inspection.add_argument("code")
    inspection.add_argument("--facility", required=True)
    inspection.add_argument("--inspector", required=True)
    inspection.add_argument("--on-date")
    inspection.add_argument("--kind", required=True, choices=vocab.INSPECTION_KINDS)
    inspection.add_argument("--result", required=True, choices=vocab.INSPECTION_RESULTS)
    inspection.add_argument("--findings-count", type=int, default=0)
    inspection.add_argument("--next-due-on", required=True)
    inspection.add_argument("--notes")

    inspection_list = leaf(
        "inspection-list", "list inspections", handlers_facilities.cmd_inspection_list
    )
    inspection_list.add_argument("--facility")
    inspection_list.add_argument("--kind", choices=vocab.INSPECTION_KINDS)
    inspection_list.add_argument("--result", choices=vocab.INSPECTION_RESULTS)
    window(inspection_list)
    as_of(inspection_list)

    inspection_overdue = leaf(
        "inspection-overdue",
        "latest inspections past next due; exits 1",
        handlers_facilities.cmd_inspection_overdue,
    )
    inspection_overdue.add_argument("--facility")
    as_of(inspection_overdue)

    contractor_add = leaf(
        "contractor-add", "register a contractor", handlers_facilities.cmd_contractor_add
    )
    contractor_add.add_argument("code")
    contractor_add.add_argument("--name", required=True)
    contractor_add.add_argument("--trade", required=True, choices=vocab.CONTRACTOR_TRADES)
    contractor_add.add_argument("--insurance-expires-on", required=True)
    contractor_add.add_argument("--email")
    contractor_add.add_argument("--phone")
    contractor_add.add_argument("--status", choices=vocab.CONTRACTOR_STATUSES, default="active")
    contractor_add.add_argument("--notes")

    contractor_list = leaf(
        "contractor-list", "list contractors", handlers_facilities.cmd_contractor_list
    )
    contractor_list.add_argument("--status", choices=vocab.CONTRACTOR_STATUSES)
    contractor_list.add_argument("--trade", choices=vocab.CONTRACTOR_TRADES)
    contractor_list.add_argument("--search")
    as_of(contractor_list)

    expiring = leaf(
        "contractor-expiring",
        "insurance expired or expiring in window; exits 1",
        handlers_facilities.cmd_contractor_expiring,
    )
    expiring.add_argument("--within-days", type=int, default=vocab.DEFAULT_INSURANCE_WINDOW_DAYS)
    as_of(expiring)

    summary = leaf(
        "summary",
        "facility attention summary; exits 1 when attention needed",
        handlers_facilities.cmd_summary,
    )
    as_of(summary)
    window(summary)

    spend = leaf(
        "spend",
        "spend by category and facility in window, exact cents",
        handlers_facilities.cmd_spend,
    )
    window(spend)
    as_of(spend)

    workload = leaf(
        "contractor-workload",
        "contractor open load and window spend; exits 1 on overdue/uninsured open work",
        handlers_facilities.cmd_contractor_workload,
    )
    window(workload)
    as_of(workload)
