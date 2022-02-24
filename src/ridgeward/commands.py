"""CLI command handlers: parse-shaped input in, domain call, payload out.

Handlers stay thin. All rules live in the domain modules; a handler only
maps arguments, enforces the actor requirement for mutations, and picks
the exit code for negative or partial answers.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from ridgeward import (
    audit,
    backup,
    conditions,
    equipment,
    incidents,
    members,
    reports,
    shifts,
    transfer,
    zones,
)
from ridgeward.config import Settings
from ridgeward.errors import ValidationError
from ridgeward.store import Store
from ridgeward.validation import require_actor

Result = tuple[object, int]


def _actor(settings: Settings) -> str:
    if settings.actor is None:
        raise ValidationError(
            "mutations require an actor: pass --actor or set RIDGEWARD_ACTOR",
            code="actor_required",
        )
    return require_actor(settings.actor)


def cmd_init(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return (
        {"database": str(settings.db_path), "schema_version": store.schema_version()},
        0,
    )


def cmd_dashboard(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return reports.dashboard(store.conn), 0


def cmd_member_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    member = members.create_member(
        store,
        _actor(settings),
        code=args.code,
        name=args.name,
        role=args.role,
        status=args.status,
        phone=args.phone or "",
        email=args.email or "",
        joined_on=args.joined_on,
        notes=args.notes or "",
    )
    return member, 0


def cmd_member_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rows = members.list_members(
        store.conn, status=args.status, role=args.role, search=args.search, limit=args.limit
    )
    return rows, 0


def cmd_member_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    member = members.get_member(store.conn, args.code)
    member["certifications"] = members.list_certifications(store.conn, member_code=args.code)
    return member, 0


def cmd_member_update(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    member = members.update_member(
        store,
        _actor(settings),
        args.code,
        name=args.name,
        role=args.role,
        status=args.status,
        phone=args.phone,
        email=args.email,
        notes=args.notes,
    )
    return member, 0


def cmd_cert_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    cert = members.add_certification(
        store,
        _actor(settings),
        member_code=args.member,
        kind=args.kind,
        issued_on=args.issued_on,
        expires_on=args.expires_on,
        issuer=args.issuer or "",
        cert_number=args.cert_number or "",
    )
    return cert, 0


def cmd_cert_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return members.list_certifications(store.conn, member_code=args.member), 0


def cmd_zone_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    zone = zones.create_zone(
        store,
        _actor(settings),
        code=args.code,
        name=args.name,
        kind=args.kind,
        difficulty=args.difficulty,
        status=args.status,
        elevation_m=args.elevation_m,
        notes=args.notes or "",
    )
    return zone, 0


def cmd_zone_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return zones.list_zones(store.conn, status=args.status, kind=args.kind, search=args.search), 0


def cmd_zone_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return zones.get_zone(store.conn, args.code), 0


def cmd_zone_status(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return zones.set_zone_status(store, _actor(settings), args.code, args.status), 0


def cmd_shift_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    shift = shifts.create_shift(
        store,
        _actor(settings),
        code=args.code,
        zone_code=args.zone,
        starts_at=args.starts_at,
        ends_at=args.ends_at,
        min_staff=args.min_staff,
        notes=args.notes or "",
    )
    return shift, 0


def cmd_shift_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return shifts.list_shifts(
        store.conn,
        zone_code=args.zone,
        status=args.status,
        from_at=args.from_at,
        to_at=args.to_at,
    ), 0


def cmd_shift_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    shift = shifts.get_shift(store.conn, args.code)
    shift["roster"] = shifts.roster(store.conn, args.code)
    return shift, 0


def cmd_shift_status(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return shifts.set_shift_status(store, _actor(settings), args.code, args.status), 0


def cmd_shift_assign(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    assignment = shifts.assign_member(
        store,
        _actor(settings),
        shift_code=args.shift,
        member_code=args.member,
        assignment_role=args.role,
    )
    return assignment, 0


def cmd_shift_assignment_status(
    store: Store, settings: Settings, args: argparse.Namespace
) -> Result:
    result = shifts.set_assignment_status(
        store,
        _actor(settings),
        shift_code=args.shift,
        member_code=args.member,
        status=args.status,
    )
    return result, 0


def cmd_incident_report(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    incident = incidents.report_incident(
        store,
        _actor(settings),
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
        store, _actor(settings), args.code, args.status, at=args.at, note=args.note or ""
    )
    return incident, 0


def cmd_incident_lead(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return incidents.assign_lead(store, _actor(settings), args.code, args.member), 0


def cmd_incident_note(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return incidents.add_note(store, _actor(settings), args.code, args.note), 0


def cmd_equipment_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    item = equipment.create_equipment(
        store,
        _actor(settings),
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
        _actor(settings),
        code=args.code,
        result=args.result,
        checked_on=args.checked_on,
        checker_member_code=args.checker,
        note=args.note or "",
    )
    return item, 0 if args.result == "pass" else 1


def cmd_equipment_retire(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return equipment.retire_equipment(store, _actor(settings), args.code), 0


def cmd_observation_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    observation = conditions.add_observation(
        store,
        _actor(settings),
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
        _actor(settings),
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
    return conditions.lift_closure(store, _actor(settings), args.closure_id), 0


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
        text = transfer.export_csv(store.conn, args.kind)
    else:
        text = transfer.export_json(store.conn, args.kind)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
        return {"written": args.output, "kind": args.kind, "format": args.format}, 0
    return text, 0


def cmd_import(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    actor = _actor(settings)
    source = Path(args.file)
    if not source.exists():
        raise ValidationError(f"import file {source} does not exist", code="file_not_found")
    fmt = args.format or source.suffix.lstrip(".").lower()
    if fmt not in ("json", "csv"):
        raise ValidationError(
            "import format must be json or csv; pass --format", code="invalid_choice"
        )
    records = transfer.parse_import_payload(source.read_text(encoding="utf-8"), args.kind, fmt)
    result = transfer.import_records(store, actor, args.kind, records)
    return result, 1 if int(str(result["failed_count"])) else 0


def cmd_backup(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return backup.backup_database(store, Path(args.destination), force=args.force), 0
