"""Argument parsing and program entry point.

Exit-code contract: 0 answered, 1 negative or partial answer,
2 unusable input or environment. Errors render as one line of text or,
with ``--json``, as an object with a stable ``error`` code.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

from ridgeward import __version__, backup, commands, vocab
from ridgeward.config import resolve_settings
from ridgeward.errors import RidgewardError
from ridgeward.render import render
from ridgeward.store import Store
from ridgeward.transfer import EXPORT_KINDS, IMPORT_KINDS


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ridgeward",
        description="Ski patrol and mountain rescue operations.",
    )
    parser.add_argument(
        "--db",
        help="database path (default: $RIDGEWARD_DB or ~/.ridgeward/ridgeward.db)",
    )
    parser.add_argument("--actor", help="who is making a change (or $RIDGEWARD_ACTOR)")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of text")
    parser.add_argument("--version", action="version", version=f"ridgeward {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="create or migrate the database")
    init.set_defaults(handler=commands.cmd_init, creates_db=True)

    dashboard = sub.add_parser("dashboard", help="operational snapshot counts")
    dashboard.set_defaults(handler=commands.cmd_dashboard)

    _member_commands(sub)
    _zone_commands(sub)
    _shift_commands(sub)
    _incident_commands(sub)
    _equipment_commands(sub)
    _condition_commands(sub)
    _report_commands(sub)

    audit_parser = sub.add_parser("audit", help="inspect the audit trail")
    audit_sub = audit_parser.add_subparsers(dest="audit_command", required=True)
    audit_list = audit_sub.add_parser("list", help="list recent audit entries")
    audit_list.add_argument("--entity")
    audit_list.add_argument("--limit", type=int, default=50)
    audit_list.set_defaults(handler=commands.cmd_audit_list)

    export = sub.add_parser("export", help="export records as JSON or CSV")
    export.add_argument("kind", choices=EXPORT_KINDS)
    export.add_argument("--format", choices=("json", "csv"), default="json")
    export.add_argument("--output", help="write to this file instead of stdout")
    export.set_defaults(handler=commands.cmd_export, raw=True)

    import_parser = sub.add_parser("import", help="import records from JSON or CSV")
    import_parser.add_argument("kind", choices=IMPORT_KINDS)
    import_parser.add_argument("file")
    import_parser.add_argument("--format", choices=("json", "csv"))
    import_parser.set_defaults(handler=commands.cmd_import)

    backup_parser = sub.add_parser("backup", help="back up the database file")
    backup_parser.add_argument("destination")
    backup_parser.add_argument("--force", action="store_true")
    backup_parser.set_defaults(handler=commands.cmd_backup)

    restore = sub.add_parser("restore", help="restore the database from a backup")
    restore.add_argument("source")
    restore.add_argument("--force", action="store_true")
    restore.set_defaults(handler=None, restore=True)
    return parser


def _member_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    member = sub.add_parser("member", help="patrol members and certifications")
    member_sub = member.add_subparsers(dest="member_command", required=True)

    add = member_sub.add_parser("add", help="add a member")
    add.add_argument("code")
    add.add_argument("--name", required=True)
    add.add_argument("--role", required=True, choices=vocab.MEMBER_ROLES)
    add.add_argument("--status", default="active", choices=vocab.MEMBER_STATUSES)
    add.add_argument("--phone")
    add.add_argument("--email")
    add.add_argument("--joined-on")
    add.add_argument("--notes")
    add.set_defaults(handler=commands.cmd_member_add)

    listing = member_sub.add_parser("list", help="list members")
    listing.add_argument("--status", choices=vocab.MEMBER_STATUSES)
    listing.add_argument("--role", choices=vocab.MEMBER_ROLES)
    listing.add_argument("--search")
    listing.add_argument("--limit", type=int, default=200)
    listing.set_defaults(handler=commands.cmd_member_list)

    show = member_sub.add_parser("show", help="show one member with certifications")
    show.add_argument("code")
    show.set_defaults(handler=commands.cmd_member_show)

    update = member_sub.add_parser("update", help="update member fields")
    update.add_argument("code")
    update.add_argument("--name")
    update.add_argument("--role", choices=vocab.MEMBER_ROLES)
    update.add_argument("--status", choices=vocab.MEMBER_STATUSES)
    update.add_argument("--phone")
    update.add_argument("--email")
    update.add_argument("--notes")
    update.set_defaults(handler=commands.cmd_member_update)

    cert = sub.add_parser("cert", help="member certifications")
    cert_sub = cert.add_subparsers(dest="cert_command", required=True)
    cert_add = cert_sub.add_parser("add", help="record a certification")
    cert_add.add_argument("--member", required=True)
    cert_add.add_argument("--kind", required=True, choices=vocab.CERTIFICATION_KINDS)
    cert_add.add_argument("--issued-on", required=True)
    cert_add.add_argument("--expires-on", required=True)
    cert_add.add_argument("--issuer")
    cert_add.add_argument("--cert-number")
    cert_add.set_defaults(handler=commands.cmd_cert_add)

    cert_list = cert_sub.add_parser("list", help="list certifications")
    cert_list.add_argument("--member")
    cert_list.set_defaults(handler=commands.cmd_cert_list)


def _zone_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    zone = sub.add_parser("zone", help="trails, lifts, and patrolled areas")
    zone_sub = zone.add_subparsers(dest="zone_command", required=True)

    add = zone_sub.add_parser("add", help="add a zone")
    add.add_argument("code")
    add.add_argument("--name", required=True)
    add.add_argument("--kind", required=True, choices=vocab.ZONE_KINDS)
    add.add_argument("--difficulty", default="unrated", choices=vocab.ZONE_DIFFICULTIES)
    add.add_argument("--status", default="open", choices=vocab.ZONE_STATUSES)
    add.add_argument("--elevation-m", type=int)
    add.add_argument("--notes")
    add.set_defaults(handler=commands.cmd_zone_add)

    listing = zone_sub.add_parser("list", help="list zones")
    listing.add_argument("--status", choices=vocab.ZONE_STATUSES)
    listing.add_argument("--kind", choices=vocab.ZONE_KINDS)
    listing.add_argument("--search")
    listing.set_defaults(handler=commands.cmd_zone_list)

    show = zone_sub.add_parser("show", help="show one zone")
    show.add_argument("code")
    show.set_defaults(handler=commands.cmd_zone_show)

    status = zone_sub.add_parser("status", help="change a zone status")
    status.add_argument("code")
    status.add_argument("status", choices=vocab.ZONE_STATUSES)
    status.set_defaults(handler=commands.cmd_zone_status)


def _shift_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    shift = sub.add_parser("shift", help="patrol shifts and assignments")
    shift_sub = shift.add_subparsers(dest="shift_command", required=True)

    add = shift_sub.add_parser("add", help="add a shift")
    add.add_argument("code")
    add.add_argument("--zone", required=True)
    add.add_argument("--starts-at", required=True)
    add.add_argument("--ends-at", required=True)
    add.add_argument("--min-staff", type=int, default=2)
    add.add_argument("--notes")
    add.set_defaults(handler=commands.cmd_shift_add)

    listing = shift_sub.add_parser("list", help="list shifts")
    listing.add_argument("--zone")
    listing.add_argument("--status", choices=vocab.SHIFT_STATUSES)
    listing.add_argument("--from", dest="from_at")
    listing.add_argument("--to", dest="to_at")
    listing.set_defaults(handler=commands.cmd_shift_list)

    show = shift_sub.add_parser("show", help="show one shift with its roster")
    show.add_argument("code")
    show.set_defaults(handler=commands.cmd_shift_show)

    status = shift_sub.add_parser("status", help="change a shift status")
    status.add_argument("code")
    status.add_argument("status", choices=vocab.SHIFT_STATUSES)
    status.set_defaults(handler=commands.cmd_shift_status)

    assign = shift_sub.add_parser("assign", help="assign a member to a shift")
    assign.add_argument("shift")
    assign.add_argument("member")
    assign.add_argument("--role", required=True, choices=vocab.ASSIGNMENT_ROLES)
    assign.set_defaults(handler=commands.cmd_shift_assign)

    assignment = shift_sub.add_parser("assignment-status", help="change an assignment status")
    assignment.add_argument("shift")
    assignment.add_argument("member")
    assignment.add_argument("status", choices=vocab.ASSIGNMENT_STATUSES)
    assignment.set_defaults(handler=commands.cmd_shift_assignment_status)


def _incident_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    incident = sub.add_parser("incident", help="incidents and rescue cases")
    incident_sub = incident.add_subparsers(dest="incident_command", required=True)

    report = incident_sub.add_parser("report", help="report a new incident")
    report.add_argument("code")
    report.add_argument("--title", required=True)
    report.add_argument("--severity", required=True, choices=vocab.INCIDENT_SEVERITIES)
    report.add_argument("--reported-at")
    report.add_argument("--zone")
    report.add_argument("--mechanism", default="other", choices=vocab.INCIDENT_MECHANISMS)
    report.add_argument("--patient-count", type=int, default=1)
    report.add_argument("--lead")
    report.add_argument("--description")
    report.set_defaults(handler=commands.cmd_incident_report)

    listing = incident_sub.add_parser("list", help="list incidents")
    listing.add_argument("--status", choices=vocab.INCIDENT_STATUSES)
    listing.add_argument("--severity", choices=vocab.INCIDENT_SEVERITIES)
    listing.add_argument("--zone")
    listing.set_defaults(handler=commands.cmd_incident_list)

    show = incident_sub.add_parser("show", help="show one incident with its timeline")
    show.add_argument("code")
    show.set_defaults(handler=commands.cmd_incident_show)

    advance = incident_sub.add_parser("advance", help="move an incident to a new status")
    advance.add_argument("code")
    advance.add_argument("status", choices=vocab.INCIDENT_STATUSES)
    advance.add_argument("--at")
    advance.add_argument("--note")
    advance.set_defaults(handler=commands.cmd_incident_advance)

    lead = incident_sub.add_parser("lead", help="assign the incident lead")
    lead.add_argument("code")
    lead.add_argument("member")
    lead.set_defaults(handler=commands.cmd_incident_lead)

    note = incident_sub.add_parser("note", help="add a timeline note")
    note.add_argument("code")
    note.add_argument("note")
    note.set_defaults(handler=commands.cmd_incident_note)


def _equipment_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    equipment = sub.add_parser("equipment", help="rescue equipment cache")
    equipment_sub = equipment.add_subparsers(dest="equipment_command", required=True)

    add = equipment_sub.add_parser("add", help="add an equipment item")
    add.add_argument("code")
    add.add_argument("--name", required=True)
    add.add_argument("--kind", required=True, choices=vocab.EQUIPMENT_KINDS)
    add.add_argument("--zone")
    add.add_argument("--serial")
    add.add_argument("--last-checked-on")
    add.set_defaults(handler=commands.cmd_equipment_add)

    listing = equipment_sub.add_parser("list", help="list equipment")
    listing.add_argument("--status", choices=vocab.EQUIPMENT_STATUSES)
    listing.add_argument("--kind", choices=vocab.EQUIPMENT_KINDS)
    listing.add_argument("--zone")
    listing.set_defaults(handler=commands.cmd_equipment_list)

    show = equipment_sub.add_parser("show", help="show one item with check history")
    show.add_argument("code")
    show.set_defaults(handler=commands.cmd_equipment_show)

    check = equipment_sub.add_parser("check", help="record an inspection check")
    check.add_argument("code")
    check.add_argument("result", choices=vocab.CHECK_RESULTS)
    check.add_argument("--checked-on")
    check.add_argument("--checker")
    check.add_argument("--note")
    check.set_defaults(handler=commands.cmd_equipment_check)

    retire = equipment_sub.add_parser("retire", help="retire an item from service")
    retire.add_argument("code")
    retire.set_defaults(handler=commands.cmd_equipment_retire)


def _condition_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    observation = sub.add_parser("observation", help="weather and avalanche observations")
    observation_sub = observation.add_subparsers(dest="observation_command", required=True)

    add = observation_sub.add_parser("add", help="record an observation")
    add.add_argument("--kind", required=True, choices=vocab.OBSERVATION_KINDS)
    add.add_argument("--summary", required=True)
    add.add_argument("--observer", required=True)
    add.add_argument("--observed-at")
    add.add_argument("--zone")
    add.add_argument("--temperature-c", type=int)
    add.add_argument("--wind-kph", type=int)
    add.add_argument("--new-snow-cm", type=int)
    add.add_argument("--danger-level", type=int)
    add.set_defaults(handler=commands.cmd_observation_add)

    listing = observation_sub.add_parser("list", help="list observations")
    listing.add_argument("--kind", choices=vocab.OBSERVATION_KINDS)
    listing.add_argument("--zone")
    listing.add_argument("--limit", type=int, default=200)
    listing.set_defaults(handler=commands.cmd_observation_list)

    closure = sub.add_parser("closure", help="trail and lift closures")
    closure_sub = closure.add_subparsers(dest="closure_command", required=True)

    closure_add = closure_sub.add_parser("add", help="close a zone")
    closure_add.add_argument("--zone", required=True)
    closure_add.add_argument("--reason", required=True, choices=vocab.CLOSURE_REASONS)
    closure_add.add_argument("--starts-at")
    closure_add.add_argument("--ends-at")
    closure_add.add_argument("--note")
    closure_add.set_defaults(handler=commands.cmd_closure_add)

    closure_list = closure_sub.add_parser("list", help="list closures")
    closure_list.add_argument("--zone")
    closure_list.add_argument("--status", choices=vocab.CLOSURE_STATUSES)
    closure_list.set_defaults(handler=commands.cmd_closure_list)

    closure_lift = closure_sub.add_parser("lift", help="lift a closure by id")
    closure_lift.add_argument("closure_id", type=int)
    closure_lift.set_defaults(handler=commands.cmd_closure_lift)


def _report_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    report = sub.add_parser("report", help="operational reports")
    report_sub = report.add_subparsers(dest="report_command", required=True)

    coverage = report_sub.add_parser("coverage", help="shifts below minimum staffing")
    coverage.add_argument("--from", dest="from_at", required=True)
    coverage.add_argument("--to", dest="to_at", required=True)
    coverage.set_defaults(handler=commands.cmd_report_coverage)

    certs = report_sub.add_parser("certs", help="certifications expiring soon")
    certs.add_argument("--within-days", type=int, default=30)
    certs.add_argument("--as-of")
    certs.set_defaults(handler=commands.cmd_report_certs)

    expired = report_sub.add_parser("expired-certs", help="lapsed certifications")
    expired.add_argument("--as-of")
    expired.set_defaults(handler=commands.cmd_report_expired_certs)

    incidents = report_sub.add_parser("incidents", help="incident statistics")
    incidents.add_argument("--from", dest="from_at")
    incidents.add_argument("--to", dest="to_at")
    incidents.set_defaults(handler=commands.cmd_report_incidents)

    equipment = report_sub.add_parser("equipment", help="equipment checks due")
    equipment.add_argument("--within-days", type=int, default=14)
    equipment.add_argument("--as-of")
    equipment.set_defaults(handler=commands.cmd_report_equipment)

    workload = report_sub.add_parser("workload", help="member hours in a window")
    workload.add_argument("--from", dest="from_at", required=True)
    workload.add_argument("--to", dest="to_at", required=True)
    workload.set_defaults(handler=commands.cmd_report_workload)

    zones = report_sub.add_parser("zones", help="zone counts by status")
    zones.set_defaults(handler=commands.cmd_report_zones)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = resolve_settings(args.db, args.actor, args.json)
    try:
        if getattr(args, "restore", False):
            payload: object = backup.restore_database(
                settings.db_path, Path(args.source), force=args.force
            )
            print(render(payload, json_output=settings.json_output))
            return 0
        store = Store(settings.db_path).open(create=bool(getattr(args, "creates_db", False)))
        try:
            handler: Callable[[Store, object, argparse.Namespace], tuple[object, int]] = (
                args.handler
            )
            payload, exit_code = handler(store, settings, args)
        finally:
            store.close()
    except RidgewardError as exc:
        if settings.json_output:
            print(render(exc.to_dict(), json_output=True), file=sys.stderr)
        else:
            print(f"error [{exc.code}]: {exc.message}", file=sys.stderr)
        return exc.exit_code
    if isinstance(payload, str):
        sys.stdout.write(payload)
    else:
        print(render(payload, json_output=settings.json_output))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
