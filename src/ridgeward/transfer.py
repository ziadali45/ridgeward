"""JSON and CSV import/export with loud, per-row validation.

Imports run in one transaction with a savepoint per row: valid rows land,
invalid rows are reported with their position and reason, and the caller
gets a partial result (exit 1) rather than a silent skip or a lost batch.
Unknown fields are refused, never ignored.
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from collections.abc import Callable

from ridgeward import (
    billing,
    equipment,
    fleet,
    materials,
    members,
    patients,
    safety,
    teams,
    telemetry,
    training,
    volunteers,
    zones,
)
from ridgeward.errors import RidgewardError, ValidationError
from ridgeward.store import Store
from ridgeward.validation import reject_unknown_fields

EXPORT_KINDS = (
    "members",
    "zones",
    "equipment",
    "certifications",
    "teams",
    "patients",
    "courses",
    "materials",
    "stations",
    "vehicles",
    "volunteers",
    "signs",
    "invoices",
    "alerts",
)
IMPORT_KINDS = (
    "members",
    "zones",
    "equipment",
    "teams",
    "courses",
    "stations",
    "vehicles",
    "volunteers",
)

_MEMBER_IMPORT_FIELDS = ("code", "name", "role", "status", "phone", "email", "joined_on", "notes")
_ZONE_IMPORT_FIELDS = ("code", "name", "kind", "difficulty", "status", "elevation_m", "notes")
_EQUIPMENT_IMPORT_FIELDS = ("code", "name", "kind", "zone_code", "serial", "last_checked_on")
_TEAM_IMPORT_FIELDS = ("code", "name", "kind", "status", "zone_code", "notes")
_COURSE_IMPORT_FIELDS = ("code", "title", "certification_kind", "duration_minutes", "provider")
_STATION_IMPORT_FIELDS = (
    "code",
    "name",
    "zone_code",
    "elevation_m",
    "status",
    "installed_on",
    "notes",
)
_VEHICLE_IMPORT_FIELDS = (
    "code",
    "name",
    "kind",
    "status",
    "odometer_km",
    "engine_hours",
    "acquired_on",
    "notes",
)
_VOLUNTEER_IMPORT_FIELDS = (
    "code",
    "name",
    "email",
    "phone",
    "joined_on",
    "orientation_on",
    "waiver_on",
    "emergency_contact",
    "notes",
)


def export_records(conn: sqlite3.Connection, kind: str) -> list[dict[str, object]]:
    if kind == "members":
        rows = members.list_members(conn, limit=100000)
        return [{field: row[field] for field in _MEMBER_IMPORT_FIELDS} for row in rows]
    if kind == "zones":
        rows = zones.list_zones(conn, limit=100000)
        return [{field: row[field] for field in _ZONE_IMPORT_FIELDS} for row in rows]
    if kind == "equipment":
        rows = equipment.list_equipment(conn, limit=100000)
        return [
            {
                "code": row["code"],
                "name": row["name"],
                "kind": row["kind"],
                "zone_code": row["zone_code"],
                "serial": row["serial"],
                "last_checked_on": row["last_checked_on"],
                "status": row["status"],
                "next_due_on": row["next_due_on"],
            }
            for row in rows
        ]
    if kind == "certifications":
        return members.list_certifications(conn)
    if kind == "teams":
        rows = teams.list_teams(conn)
        return [{field: row[field] for field in _TEAM_IMPORT_FIELDS} for row in rows]
    if kind == "patients":
        return patients.list_patients(conn)
    if kind == "courses":
        rows = training.list_courses(conn)
        return [{field: row[field] for field in _COURSE_IMPORT_FIELDS} for row in rows]
    if kind == "materials":
        return materials.list_stock(conn)
    if kind == "stations":
        rows = telemetry.list_stations(conn)
        return [{field: row[field] for field in _STATION_IMPORT_FIELDS} for row in rows]
    if kind == "vehicles":
        rows = fleet.list_vehicles(conn)
        return [{field: row[field] for field in _VEHICLE_IMPORT_FIELDS} for row in rows]
    if kind == "volunteers":
        rows = volunteers.list_volunteers(conn)
        return [{field: row[field] for field in _VOLUNTEER_IMPORT_FIELDS} for row in rows]
    if kind == "signs":
        return safety.list_signs(conn)
    if kind == "invoices":
        return billing.list_invoices(conn)
    if kind == "alerts":
        return telemetry.list_alerts(conn)
    raise ValidationError(
        f"kind must be one of {', '.join(EXPORT_KINDS)}, got {kind!r}", code="invalid_choice"
    )


def export_json(conn: sqlite3.Connection, kind: str) -> str:
    payload = {"kind": kind, "records": export_records(conn, kind)}
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def export_csv(conn: sqlite3.Connection, kind: str) -> str:
    records = export_records(conn, kind)
    if not records:
        raise ValidationError(
            f"no {kind} records to export; CSV needs at least one row for headers",
            code="empty_export",
        )
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(records[0].keys()))
    writer.writeheader()
    for record in records:
        writer.writerow({key: "" if value is None else value for key, value in record.items()})
    return buffer.getvalue()


def _text_field(record: dict[str, object], field: str, default: str = "") -> str:
    value = record.get(field, default)
    if value is None:
        return default
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text, got {value!r}", code="invalid_type")
    return value


def _optional_text_field(record: dict[str, object], field: str) -> str | None:
    value = record.get(field)
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text, got {value!r}", code="invalid_type")
    return value


def _optional_int_field(record: dict[str, object], field: str) -> int | None:
    value = record.get(field)
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValidationError(f"{field} must be an integer, got {value!r}", code="invalid_type")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            raise ValidationError(
                f"{field} must be an integer, got {value!r}", code="invalid_int"
            ) from None
    raise ValidationError(f"{field} must be an integer, got {value!r}", code="invalid_type")


def _import_member(store: Store, actor: str, record: dict[str, object]) -> dict[str, object]:
    reject_unknown_fields(record, _MEMBER_IMPORT_FIELDS, "member record")
    return members.create_member(
        store,
        actor,
        code=_text_field(record, "code"),
        name=_text_field(record, "name"),
        role=_text_field(record, "role"),
        status=_text_field(record, "status", "active") or "active",
        phone=_text_field(record, "phone"),
        email=_text_field(record, "email"),
        joined_on=_optional_text_field(record, "joined_on"),
        notes=_text_field(record, "notes"),
    )


def _import_zone(store: Store, actor: str, record: dict[str, object]) -> dict[str, object]:
    reject_unknown_fields(record, _ZONE_IMPORT_FIELDS, "zone record")
    return zones.create_zone(
        store,
        actor,
        code=_text_field(record, "code"),
        name=_text_field(record, "name"),
        kind=_text_field(record, "kind"),
        difficulty=_text_field(record, "difficulty", "unrated") or "unrated",
        status=_text_field(record, "status", "open") or "open",
        elevation_m=_optional_int_field(record, "elevation_m"),
        notes=_text_field(record, "notes"),
    )


def _import_equipment(store: Store, actor: str, record: dict[str, object]) -> dict[str, object]:
    reject_unknown_fields(record, _EQUIPMENT_IMPORT_FIELDS, "equipment record")
    return equipment.create_equipment(
        store,
        actor,
        code=_text_field(record, "code"),
        name=_text_field(record, "name"),
        kind=_text_field(record, "kind"),
        zone_code=_optional_text_field(record, "zone_code"),
        serial=_text_field(record, "serial"),
        last_checked_on=_optional_text_field(record, "last_checked_on"),
    )


def _import_team(store: Store, actor: str, record: dict[str, object]) -> dict[str, object]:
    reject_unknown_fields(record, _TEAM_IMPORT_FIELDS, "team record")
    return teams.create_team(
        store,
        actor,
        code=_text_field(record, "code"),
        name=_text_field(record, "name"),
        kind=_text_field(record, "kind"),
        status=_text_field(record, "status", "standby") or "standby",
        zone_code=_optional_text_field(record, "zone_code"),
        notes=_text_field(record, "notes"),
    )


def _import_course(store: Store, actor: str, record: dict[str, object]) -> dict[str, object]:
    reject_unknown_fields(record, _COURSE_IMPORT_FIELDS, "course record")
    duration = _optional_int_field(record, "duration_minutes")
    if duration is None:
        raise ValidationError("duration_minutes is required", code="missing_field")
    return training.create_course(
        store,
        actor,
        code=_text_field(record, "code"),
        title=_text_field(record, "title"),
        certification_kind=_text_field(record, "certification_kind"),
        duration_minutes=duration,
        provider=_text_field(record, "provider"),
    )


def _import_station(store: Store, actor: str, record: dict[str, object]) -> dict[str, object]:
    reject_unknown_fields(record, _STATION_IMPORT_FIELDS, "station record")
    return telemetry.create_station(
        store,
        actor,
        code=_text_field(record, "code"),
        name=_text_field(record, "name"),
        zone_code=_optional_text_field(record, "zone_code"),
        elevation_m=_optional_int_field(record, "elevation_m"),
        status=_text_field(record, "status", "active") or "active",
        installed_on=_optional_text_field(record, "installed_on"),
        notes=_text_field(record, "notes"),
    )


def _import_vehicle(store: Store, actor: str, record: dict[str, object]) -> dict[str, object]:
    reject_unknown_fields(record, _VEHICLE_IMPORT_FIELDS, "vehicle record")
    return fleet.create_vehicle(
        store,
        actor,
        code=_text_field(record, "code"),
        name=_text_field(record, "name"),
        kind=_text_field(record, "kind"),
        status=_text_field(record, "status", "in_service") or "in_service",
        odometer_km=_optional_int_field(record, "odometer_km") or 0,
        engine_hours=_optional_int_field(record, "engine_hours") or 0,
        acquired_on=_optional_text_field(record, "acquired_on"),
        notes=_text_field(record, "notes"),
    )


def _import_volunteer(store: Store, actor: str, record: dict[str, object]) -> dict[str, object]:
    reject_unknown_fields(record, _VOLUNTEER_IMPORT_FIELDS, "volunteer record")
    return volunteers.create_volunteer(
        store,
        actor,
        code=_text_field(record, "code"),
        name=_text_field(record, "name"),
        email=_text_field(record, "email"),
        phone=_text_field(record, "phone"),
        joined_on=_optional_text_field(record, "joined_on"),
        orientation_on=_optional_text_field(record, "orientation_on"),
        waiver_on=_optional_text_field(record, "waiver_on"),
        emergency_contact=_text_field(record, "emergency_contact"),
        notes=_text_field(record, "notes"),
    )


_IMPORTERS: dict[str, Callable[[Store, str, dict[str, object]], dict[str, object]]] = {
    "members": _import_member,
    "zones": _import_zone,
    "equipment": _import_equipment,
    "teams": _import_team,
    "courses": _import_course,
    "stations": _import_station,
    "vehicles": _import_vehicle,
    "volunteers": _import_volunteer,
}


def parse_import_payload(text: str, kind: str, fmt: str) -> list[dict[str, object]]:
    if kind not in IMPORT_KINDS:
        raise ValidationError(
            f"kind must be one of {', '.join(IMPORT_KINDS)}, got {kind!r}", code="invalid_choice"
        )
    if fmt == "json":
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValidationError(
                f"import file is not valid JSON: {exc}", code="invalid_json"
            ) from None
        if isinstance(payload, dict):
            payload_kind = payload.get("kind")
            if payload_kind is not None and payload_kind != kind:
                raise ValidationError(
                    f"import file holds {payload_kind!r} records, not {kind!r}",
                    code="kind_mismatch",
                )
            records = payload.get("records")
        else:
            records = payload
        if not isinstance(records, list):
            raise ValidationError(
                "JSON import must be a list of records or an object with a 'records' list",
                code="invalid_import_shape",
            )
        parsed: list[dict[str, object]] = []
        for index, record in enumerate(records, start=1):
            if not isinstance(record, dict):
                raise ValidationError(
                    f"record {index} is not an object", code="invalid_import_shape"
                )
            parsed.append({str(key): value for key, value in record.items()})
        return parsed
    if fmt == "csv":
        reader = csv.DictReader(io.StringIO(text))
        if reader.fieldnames is None:
            raise ValidationError("CSV import has no header row", code="invalid_csv")
        rows: list[dict[str, object]] = []
        for row in reader:
            if None in row:
                raise ValidationError("CSV row has more values than the header", code="invalid_csv")
            rows.append({key: value for key, value in row.items() if key is not None})
        return rows
    raise ValidationError(f"format must be json or csv, got {fmt!r}", code="invalid_choice")


def import_records(
    store: Store, actor: str, kind: str, records: list[dict[str, object]]
) -> dict[str, object]:
    importer = _IMPORTERS.get(kind)
    if importer is None:
        raise ValidationError(
            f"kind must be one of {', '.join(IMPORT_KINDS)}, got {kind!r}", code="invalid_choice"
        )
    if not records:
        raise ValidationError("import contains no records", code="empty_import")
    imported: list[str] = []
    failures: list[dict[str, object]] = []
    with store.write_transaction():
        for index, record in enumerate(records, start=1):
            try:
                with store.savepoint(f"import_row_{index}"):
                    created = importer(store, actor, record)
            except RidgewardError as exc:
                failures.append({"row": index, "error": exc.code, "message": exc.message})
            else:
                imported.append(str(created["code"]))
    return {
        "kind": kind,
        "imported": imported,
        "imported_count": len(imported),
        "failed_count": len(failures),
        "failures": failures,
    }
