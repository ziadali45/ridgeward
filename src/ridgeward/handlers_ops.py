"""Handlers for incidents, equipment, conditions, reports, and transfer."""

from __future__ import annotations

import argparse
from pathlib import Path

from ridgeward import (
    audit,
    backup,
    briefing,
    conditions,
    conditions_reports,
    equipment,
    error_journal,
    error_journal_reports,
    exports_render,
    incident_activity,
    incident_reports,
    incidents,
    observability,
    observability_metrics,
    reports,
    transfer,
)
from ridgeward import handlers_common as hc
from ridgeward.config import Settings
from ridgeward.errors import ValidationError
from ridgeward.handlers_common import Result, actor
from ridgeward.store import Store


def cmd_init(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return ({"database": str(settings.db_path), "schema_version": store.schema_version()}, 0)


cmd_dashboard = hc.read(reports.dashboard)


def cmd_health(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    result = observability.health(store.conn, settings.db_path)
    return result, 0 if result["status"] == "ok" else 1


def cmd_metrics(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    payload = observability_metrics.metrics(store.conn)
    if args.format == "prometheus":
        return observability_metrics.render_prometheus(payload), 0
    return payload, 0


cmd_incident_report = hc.write(
    incidents.report_incident,
    fields=(
        "code title severity reported_at",
        ("zone_code", "zone"),
        "mechanism patient_count",
        ("lead_member_code", "lead"),
        hc.blank("description"),
    ),
)
cmd_incident_list = hc.read(
    incident_activity.list_incidents, fields=("status severity", ("zone_code", "zone"))
)


cmd_incident_show = hc.detail(
    incidents.get_incident, ("timeline", incident_activity.timeline, None)
)


cmd_incident_advance = hc.write(
    incidents.advance_incident, positional="code status", fields=("at", hc.blank("note"))
)
cmd_incident_lead = hc.write(incident_activity.assign_lead, positional="code member")
cmd_incident_note = hc.write(incident_activity.add_note, positional="code note")
cmd_incident_timeline_summary = hc.read(
    incident_reports.timeline_summary,
    positional="code",
    fields=("gap_threshold_minutes",),
    negative=hc.key_negative("quiet_periods"),
)
cmd_incident_ageing = hc.read(
    incident_reports.incident_ageing,
    fields=("as_of stale_after_minutes",),
    negative=hc.key_negative("stale_count"),
)

cmd_equipment_add = hc.write(
    equipment.create_equipment,
    fields=("code name kind", ("zone_code", "zone"), hc.blank("serial"), "last_checked_on"),
)
cmd_equipment_list = hc.read(
    equipment.list_equipment, fields=("status kind", ("zone_code", "zone"))
)


cmd_equipment_show = hc.detail(equipment.get_equipment, ("checks", equipment.check_history, None))


def cmd_equipment_check(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    item = equipment.record_check(
        store,
        actor(settings),
        code=args.code,
        result=args.result,
        checked_on=args.checked_on,
        checker_member_code=args.checker,
        note=args.note or "",
    )
    return item, 0 if args.result == "pass" else 1


cmd_equipment_retire = hc.write(equipment.retire_equipment, positional="code")
cmd_observation_add = hc.write(
    conditions.add_observation,
    fields=(
        "kind summary observer observed_at",
        ("zone_code", "zone"),
        "temperature_c wind_kph new_snow_cm danger_level",
    ),
)
cmd_observation_list = hc.read(
    conditions.list_observations, fields=("kind", ("zone_code", "zone"), "limit")
)
cmd_closure_add = hc.write(
    conditions.create_closure,
    fields=(("zone_code", "zone"), "reason starts_at ends_at", hc.blank("note")),
)
cmd_closure_list = hc.read(conditions.list_closures, fields=(("zone_code", "zone"), "status"))
cmd_closure_lift = hc.write(conditions.lift_closure, positional="closure_id")
cmd_observation_trends = hc.read(
    conditions_reports.observation_trends,
    fields=("as_of days", ("zone_code", "zone")),
    negative=hc.key_negative("high_danger_count"),
)
cmd_closure_history = hc.read(
    conditions_reports.closure_history,
    fields=("as_of", ("zone_code", "zone")),
    negative=hc.key_negative("overdue_count"),
)
cmd_report_coverage = hc.read(
    reports.coverage_gaps, fields=("from_at to_at",), negative=hc.rows_negative
)
cmd_report_certs = hc.read(
    reports.expiring_certifications, fields=("within_days as_of",), negative=hc.rows_negative
)
cmd_report_expired_certs = hc.read(
    reports.expired_certifications, fields=("as_of",), negative=hc.rows_negative
)
cmd_report_incidents = hc.read(reports.incident_summary, fields=("from_at to_at",))


def cmd_report_equipment(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rows, overdue = reports.equipment_due(
        store.conn, within_days=args.within_days, as_of=args.as_of
    )
    return rows, 1 if overdue else 0


cmd_report_workload = hc.read(reports.member_workload, fields=("from_at to_at",))
cmd_report_zones = hc.read(reports.zone_status_summary)
cmd_audit_list = hc.read(audit.list_audit, fields=("entity limit",))


def cmd_export(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    if args.format == "csv":
        text = exports_render.export_csv(store.conn, args.kind)
    else:
        text = exports_render.export_json(store.conn, args.kind)
    if args.output:
        exports_render.write_export(Path(args.output), text)
        return {"written": args.output, "kind": args.kind, "format": args.format}, 0
    return text, 0


def cmd_import(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    actor_name = actor(settings)
    source = Path(args.file)
    if not source.exists():
        raise ValidationError(f"import file {source} does not exist", code="file_not_found")
    fmt = args.format or source.suffix.lstrip(".").lower()
    if fmt not in ("json", "csv"):
        raise ValidationError(
            "import format must be json or csv; pass --format", code="invalid_choice"
        )
    records = transfer.parse_import_payload(source.read_text(encoding="utf-8"), args.kind, fmt)
    result = transfer.import_records(store, actor_name, args.kind, records)
    return result, 1 if int(str(result["failed_count"])) else 0


def cmd_backup(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return backup.backup_database(store, Path(args.destination), force=args.force), 0


cmd_errors_list = hc.read(
    error_journal.list_events,
    fields=(
        "code since until limit",
        ("command", "command_filter"),
        ("actor", "actor_filter"),
        ("exit_code", "exit_code_filter"),
    ),
)
cmd_errors_summary = hc.read(
    error_journal_reports.summary, fields=("days",), negative=hc.key_negative("total")
)
cmd_errors_trend = hc.read(
    error_journal_reports.trend, fields=("days",), negative=hc.key_negative("total")
)
cmd_errors_prune = hc.write(error_journal.prune, fields=("older_than_days",))


def cmd_report_briefing(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    result = briefing.morning_briefing(store.conn, on_date=args.on_date)
    return result, 0 if result["quiet"] else 1
