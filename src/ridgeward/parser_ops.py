"""Argument definitions for incidents, equipment, conditions, and reports."""

from __future__ import annotations

import argparse

from ridgeward import handlers_ops, vocab
from ridgeward.exports import EXPORT_KINDS
from ridgeward.transfer import IMPORT_KINDS


def add_incident_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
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
    report.set_defaults(handler=handlers_ops.cmd_incident_report)

    listing = incident_sub.add_parser("list", help="list incidents")
    listing.add_argument("--status", choices=vocab.INCIDENT_STATUSES)
    listing.add_argument("--severity", choices=vocab.INCIDENT_SEVERITIES)
    listing.add_argument("--zone")
    listing.set_defaults(handler=handlers_ops.cmd_incident_list)

    show = incident_sub.add_parser("show", help="show one incident with its timeline")
    show.add_argument("code")
    show.set_defaults(handler=handlers_ops.cmd_incident_show)

    advance = incident_sub.add_parser("advance", help="move an incident to a new status")
    advance.add_argument("code")
    advance.add_argument("status", choices=vocab.INCIDENT_STATUSES)
    advance.add_argument("--at")
    advance.add_argument("--note")
    advance.set_defaults(handler=handlers_ops.cmd_incident_advance)

    lead = incident_sub.add_parser("lead", help="assign the incident lead")
    lead.add_argument("code")
    lead.add_argument("member")
    lead.set_defaults(handler=handlers_ops.cmd_incident_lead)

    note = incident_sub.add_parser("note", help="add a timeline note")
    note.add_argument("code")
    note.add_argument("note")
    note.set_defaults(handler=handlers_ops.cmd_incident_note)

    timeline = incident_sub.add_parser("timeline-summary", help="timeline offsets and gaps")
    timeline.add_argument("code")
    timeline.add_argument("--gap-threshold-minutes", type=int, default=60)
    timeline.set_defaults(handler=handlers_ops.cmd_incident_timeline_summary)

    ageing = incident_sub.add_parser("ageing", help="open incidents by exact age")
    ageing.add_argument("--as-of")
    ageing.add_argument("--stale-after-minutes", type=int, default=240)
    ageing.set_defaults(handler=handlers_ops.cmd_incident_ageing)


def add_equipment_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    equipment = sub.add_parser("equipment", help="rescue equipment cache")
    equipment_sub = equipment.add_subparsers(dest="equipment_command", required=True)

    add = equipment_sub.add_parser("add", help="add an equipment item")
    add.add_argument("code")
    add.add_argument("--name", required=True)
    add.add_argument("--kind", required=True, choices=vocab.EQUIPMENT_KINDS)
    add.add_argument("--zone")
    add.add_argument("--serial")
    add.add_argument("--last-checked-on")
    add.set_defaults(handler=handlers_ops.cmd_equipment_add)

    listing = equipment_sub.add_parser("list", help="list equipment")
    listing.add_argument("--status", choices=vocab.EQUIPMENT_STATUSES)
    listing.add_argument("--kind", choices=vocab.EQUIPMENT_KINDS)
    listing.add_argument("--zone")
    listing.set_defaults(handler=handlers_ops.cmd_equipment_list)

    show = equipment_sub.add_parser("show", help="show one item with check history")
    show.add_argument("code")
    show.set_defaults(handler=handlers_ops.cmd_equipment_show)

    check = equipment_sub.add_parser("check", help="record an inspection check")
    check.add_argument("code")
    check.add_argument("result", choices=vocab.CHECK_RESULTS)
    check.add_argument("--checked-on")
    check.add_argument("--checker")
    check.add_argument("--note")
    check.set_defaults(handler=handlers_ops.cmd_equipment_check)

    retire = equipment_sub.add_parser("retire", help="retire an item from service")
    retire.add_argument("code")
    retire.set_defaults(handler=handlers_ops.cmd_equipment_retire)


def add_condition_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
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
    add.set_defaults(handler=handlers_ops.cmd_observation_add)

    listing = observation_sub.add_parser("list", help="list observations")
    listing.add_argument("--kind", choices=vocab.OBSERVATION_KINDS)
    listing.add_argument("--zone")
    listing.add_argument("--limit", type=int, default=200)
    listing.set_defaults(handler=handlers_ops.cmd_observation_list)

    trends = observation_sub.add_parser("trends", help="observation trend over a window")
    trends.add_argument("--as-of")
    trends.add_argument("--days", type=int, default=7)
    trends.add_argument("--zone")
    trends.set_defaults(handler=handlers_ops.cmd_observation_trends)

    closure = sub.add_parser("closure", help="trail and lift closures")
    closure_sub = closure.add_subparsers(dest="closure_command", required=True)

    closure_add = closure_sub.add_parser("add", help="close a zone")
    closure_add.add_argument("--zone", required=True)
    closure_add.add_argument("--reason", required=True, choices=vocab.CLOSURE_REASONS)
    closure_add.add_argument("--starts-at")
    closure_add.add_argument("--ends-at")
    closure_add.add_argument("--note")
    closure_add.set_defaults(handler=handlers_ops.cmd_closure_add)

    closure_list = closure_sub.add_parser("list", help="list closures")
    closure_list.add_argument("--zone")
    closure_list.add_argument("--status", choices=vocab.CLOSURE_STATUSES)
    closure_list.set_defaults(handler=handlers_ops.cmd_closure_list)

    closure_lift = closure_sub.add_parser("lift", help="lift a closure by id")
    closure_lift.add_argument("closure_id", type=int)
    closure_lift.set_defaults(handler=handlers_ops.cmd_closure_lift)

    history = closure_sub.add_parser("history", help="closure minutes by zone and reason")
    history.add_argument("--as-of")
    history.add_argument("--zone")
    history.set_defaults(handler=handlers_ops.cmd_closure_history)


def add_report_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    report = sub.add_parser("report", help="operational reports")
    report_sub = report.add_subparsers(dest="report_command", required=True)

    coverage = report_sub.add_parser("coverage", help="shifts below minimum staffing")
    coverage.add_argument("--from", dest="from_at", required=True)
    coverage.add_argument("--to", dest="to_at", required=True)
    coverage.set_defaults(handler=handlers_ops.cmd_report_coverage)

    certs = report_sub.add_parser("certs", help="certifications expiring soon")
    certs.add_argument("--within-days", type=int, default=30)
    certs.add_argument("--as-of")
    certs.set_defaults(handler=handlers_ops.cmd_report_certs)

    expired = report_sub.add_parser("expired-certs", help="lapsed certifications")
    expired.add_argument("--as-of")
    expired.set_defaults(handler=handlers_ops.cmd_report_expired_certs)

    incidents = report_sub.add_parser("incidents", help="incident statistics")
    incidents.add_argument("--from", dest="from_at")
    incidents.add_argument("--to", dest="to_at")
    incidents.set_defaults(handler=handlers_ops.cmd_report_incidents)

    equipment = report_sub.add_parser("equipment", help="equipment checks due")
    equipment.add_argument("--within-days", type=int, default=14)
    equipment.add_argument("--as-of")
    equipment.set_defaults(handler=handlers_ops.cmd_report_equipment)

    workload = report_sub.add_parser("workload", help="member hours in a window")
    workload.add_argument("--from", dest="from_at", required=True)
    workload.add_argument("--to", dest="to_at", required=True)
    workload.set_defaults(handler=handlers_ops.cmd_report_workload)

    zones = report_sub.add_parser("zones", help="zone counts by status")
    zones.set_defaults(handler=handlers_ops.cmd_report_zones)

    briefing = report_sub.add_parser("briefing", help="morning attention list across all areas")
    briefing.add_argument("--on-date")
    briefing.set_defaults(handler=handlers_ops.cmd_report_briefing)


def add_core_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Setup, overview, audit, transfer, and backup command definitions."""
    init = sub.add_parser("init", help="create or migrate the database")
    init.set_defaults(handler=handlers_ops.cmd_init, creates_db=True)

    dashboard = sub.add_parser("dashboard", help="operational snapshot counts")
    dashboard.set_defaults(handler=handlers_ops.cmd_dashboard)

    health = sub.add_parser("health", help="database health checks with evidence")
    health.set_defaults(handler=handlers_ops.cmd_health)

    metrics = sub.add_parser("metrics", help="table counts and open-work gauges")
    metrics.add_argument("--format", choices=("text", "prometheus"), default="text")
    metrics.set_defaults(handler=handlers_ops.cmd_metrics)

    errors_parser = sub.add_parser("errors", help="inspect the local error journal")
    errors_sub = errors_parser.add_subparsers(dest="errors_command", required=True)
    errors_list = errors_sub.add_parser("list", help="list recent error events")
    errors_list.add_argument("--code")
    errors_list.add_argument("--command", dest="command_filter")
    errors_list.add_argument("--actor", dest="actor_filter")
    errors_list.add_argument("--exit-code", dest="exit_code_filter", type=int)
    errors_list.add_argument("--since")
    errors_list.add_argument("--until")
    errors_list.add_argument("--limit", type=int, default=50)
    errors_list.set_defaults(handler=handlers_ops.cmd_errors_list)
    errors_summary = errors_sub.add_parser("summary", help="error counts by code and command")
    errors_summary.add_argument("--days", type=int, default=30)
    errors_summary.set_defaults(handler=handlers_ops.cmd_errors_summary)
    errors_trend = errors_sub.add_parser("trend", help="daily error counts, quiet days included")
    errors_trend.add_argument("--days", type=int, default=14)
    errors_trend.set_defaults(handler=handlers_ops.cmd_errors_trend)
    errors_prune = errors_sub.add_parser("prune", help="delete old error events")
    errors_prune.add_argument("--older-than-days", type=int, required=True)
    errors_prune.set_defaults(handler=handlers_ops.cmd_errors_prune)

    audit_parser = sub.add_parser("audit", help="inspect the audit trail")
    audit_sub = audit_parser.add_subparsers(dest="audit_command", required=True)
    audit_list = audit_sub.add_parser("list", help="list recent audit entries")
    audit_list.add_argument("--entity")
    audit_list.add_argument("--limit", type=int, default=50)
    audit_list.set_defaults(handler=handlers_ops.cmd_audit_list)

    export = sub.add_parser("export", help="export records as JSON or CSV")
    export.add_argument("kind", choices=EXPORT_KINDS)
    export.add_argument("--format", choices=("json", "csv"), default="json")
    export.add_argument("--output", help="write to this file instead of stdout")
    export.set_defaults(handler=handlers_ops.cmd_export)

    import_parser = sub.add_parser("import", help="import records from JSON or CSV")
    import_parser.add_argument("kind", choices=IMPORT_KINDS)
    import_parser.add_argument("file")
    import_parser.add_argument("--format", choices=("json", "csv"))
    import_parser.set_defaults(handler=handlers_ops.cmd_import)

    backup_parser = sub.add_parser("backup", help="back up the database file")
    backup_parser.add_argument("destination")
    backup_parser.add_argument("--force", action="store_true")
    backup_parser.set_defaults(handler=handlers_ops.cmd_backup)

    restore = sub.add_parser("restore", help="restore the database from a backup")
    restore.add_argument("source")
    restore.add_argument("--force", action="store_true")
    restore.set_defaults(handler=None, restore=True)
