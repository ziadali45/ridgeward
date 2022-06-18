"""Handlers for incidents, equipment, conditions, reports, and transfer."""

from __future__ import annotations

import argparse
from pathlib import Path

from ridgeward import (
    audit,
    backup,
    briefing,
    conditions,
    equipment,
    error_journal,
    exports,
    incidents,
    observability,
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


def cmd_dashboard(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return reports.dashboard(store.conn), 0


def cmd_health(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    result = observability.health(store.conn, settings.db_path)
    return result, 0 if result["status"] == "ok" else 1


def cmd_metrics(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    payload = observability.metrics(store.conn)
    if args.format == "prometheus":
        return observability.render_prometheus(payload), 0
    return payload, 0


def cmd_incident_report(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    incident = incidents.report_incident(
        store,
        actor(settings),
        code=args.code,
        title=args.title,
        severity=args.severity,
        reported_at=args.reported_at,
        zone_code=args.zone,
        mechanism=args.mechanism,
        patient_count=args.patient_count,
        lead_member_code=args.lead,
        description=args.description or "",
    )
    return incident, 0


def cmd_incident_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return incidents.list_incidents(
        store.conn, status=args.status, severity=args.severity, zone_code=args.zone
    ), 0


def cmd_incident_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    incident = incidents.get_incident(store.conn, args.code)
    incident["timeline"] = incidents.timeline(store.conn, args.code)
    return incident, 0


def cmd_incident_advance(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    incident = incidents.advance_incident(
        store, actor(settings), args.code, args.status, at=args.at, note=args.note or ""
    )
    return incident, 0


def cmd_incident_lead(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return incidents.assign_lead(store, actor(settings), args.code, args.member), 0


def cmd_incident_note(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return incidents.add_note(store, actor(settings), args.code, args.note), 0


def cmd_equipment_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    item = equipment.create_equipment(
        store,
        actor(settings),
        code=args.code,
        name=args.name,
        kind=args.kind,
        zone_code=args.zone,
        serial=args.serial or "",
        last_checked_on=args.last_checked_on,
    )
    return item, 0


def cmd_equipment_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return equipment.list_equipment(
        store.conn, status=args.status, kind=args.kind, zone_code=args.zone
    ), 0


def cmd_equipment_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    item = equipment.get_equipment(store.conn, args.code)
    item["checks"] = equipment.check_history(store.conn, args.code)
    return item, 0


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


def cmd_equipment_retire(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return equipment.retire_equipment(store, actor(settings), args.code), 0


def cmd_observation_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    observation = conditions.add_observation(
        store,
        actor(settings),
        kind=args.kind,
        summary=args.summary,
        observer=args.observer,
        observed_at=args.observed_at,
        zone_code=args.zone,
        temperature_c=args.temperature_c,
        wind_kph=args.wind_kph,
        new_snow_cm=args.new_snow_cm,
        danger_level=args.danger_level,
    )
    return observation, 0


def cmd_observation_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return conditions.list_observations(
        store.conn, kind=args.kind, zone_code=args.zone, limit=args.limit
    ), 0


def cmd_closure_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    closure = conditions.create_closure(
        store,
        actor(settings),
        zone_code=args.zone,
        reason=args.reason,
        starts_at=args.starts_at,
        ends_at=args.ends_at,
        note=args.note or "",
    )
    return closure, 0


def cmd_closure_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return conditions.list_closures(store.conn, zone_code=args.zone, status=args.status), 0


def cmd_closure_lift(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return conditions.lift_closure(store, actor(settings), args.closure_id), 0


def cmd_report_coverage(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    gaps = reports.coverage_gaps(store.conn, from_at=args.from_at, to_at=args.to_at)
    return gaps, 1 if gaps else 0


def cmd_report_certs(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rows = reports.expiring_certifications(
        store.conn, within_days=args.within_days, as_of=args.as_of
    )
    return rows, 1 if rows else 0


def cmd_report_expired_certs(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rows = reports.expired_certifications(store.conn, as_of=args.as_of)
    return rows, 1 if rows else 0


def cmd_report_incidents(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    summary = reports.incident_summary(store.conn, from_at=args.from_at, to_at=args.to_at)
    return summary, 0


def cmd_report_equipment(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rows = reports.equipment_due(store.conn, within_days=args.within_days, as_of=args.as_of)
    overdue = any(int(str(row["days_left"])) < 0 for row in rows)
    return rows, 1 if overdue else 0


def cmd_report_workload(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return reports.member_workload(store.conn, from_at=args.from_at, to_at=args.to_at), 0


def cmd_report_zones(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return reports.zone_status_summary(store.conn), 0


def cmd_audit_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return audit.list_audit(store.conn, entity=args.entity, limit=args.limit), 0


def cmd_export(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    if args.format == "csv":
        text = exports.export_csv(store.conn, args.kind)
    else:
        text = exports.export_json(store.conn, args.kind)
    if args.output:
        exports.write_export(Path(args.output), text)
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


cmd_errors_list = hc.read(error_journal.list_events, fields=("code", "command", "since", "limit"))
cmd_errors_summary = hc.read(
    error_journal.summary, fields=("days",), negative=hc.key_negative("total")
)
cmd_errors_prune = hc.write(error_journal.prune, fields=("older_than_days",))


def cmd_report_briefing(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    result = briefing.morning_briefing(store.conn, on_date=args.on_date)
    return result, 0 if result["quiet"] else 1
