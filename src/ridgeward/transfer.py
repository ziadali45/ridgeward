"""JSON and CSV import with loud, per-row validation.

Imports run in one transaction with a savepoint per row: valid rows land,
invalid rows are reported with their position and reason, and the caller
gets a partial result (exit 1) rather than a silent skip or a lost batch.
Unknown fields are refused, never ignored.
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Callable

from ridgeward import (
    assets,
    equipment,
    fleet,
    members,
    scheduling,
    teams,
    telemetry,
    training,
    validation,
    vocab,
    volunteers,
    zones,
)
from ridgeward import debrief_actions as _actions
from ridgeward import standdowns as _standdowns
from ridgeward import terrain_boundary as _boundary
from ridgeward import terrain_features as _features
from ridgeward import wellness as _wellness
from ridgeward.errors import RidgewardError, ValidationError
from ridgeward.exports import (
    ACTION_FIELDS,
    ASSET_FIELDS,
    CHECKIN_FIELDS,
    COURSE_FIELDS,
    EQUIPMENT_FIELDS,
    FEATURE_FIELDS,
    MEMBER_FIELDS,
    REQUIREMENT_FIELDS,
    SEGMENT_FIELDS,
    STANDDOWN_FIELDS,
    STATION_FIELDS,
    TEAM_FIELDS,
    VEHICLE_FIELDS,
    VOLUNTEER_FIELDS,
    ZONE_FIELDS,
)
from ridgeward.store import Store

IMPORT_KINDS = (
    "members",
    "zones",
    "equipment",
    "teams",
    "courses",
    "stations",
    "vehicles",
    "volunteers",
    "requirements",
    "assets",
    "segments",
    "features",
    "checkins",
    "standdowns",
    "actions",
)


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
    validation.reject_unknown_fields(record, MEMBER_FIELDS, "member record")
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
    validation.reject_unknown_fields(record, ZONE_FIELDS, "zone record")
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
    validation.reject_unknown_fields(record, EQUIPMENT_FIELDS, "equipment record")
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
    validation.reject_unknown_fields(record, TEAM_FIELDS, "team record")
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
    validation.reject_unknown_fields(record, COURSE_FIELDS, "course record")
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
    validation.reject_unknown_fields(record, STATION_FIELDS, "station record")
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
    validation.reject_unknown_fields(record, VEHICLE_FIELDS, "vehicle record")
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
    validation.reject_unknown_fields(record, VOLUNTEER_FIELDS, "volunteer record")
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


def _required_int_field(record: dict[str, object], field: str) -> int:
    value = _optional_int_field(record, field)
    if value is None:
        raise ValidationError(f"{field} is required", code="missing_field")
    return value


def _weekdays_field(record: dict[str, object]) -> str | None:
    """Weekdays as the export comma list, or a JSON list of day codes."""
    value = record.get("weekdays")
    if value is None or value == "":
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(isinstance(day, str) for day in value):
        return ",".join(value) or None
    raise ValidationError(
        f"weekdays must be text or a list of day codes, got {value!r}", code="invalid_type"
    )


def _import_requirement(store: Store, actor: str, record: dict[str, object]) -> dict[str, object]:
    validation.reject_unknown_fields(record, REQUIREMENT_FIELDS, "requirement record")
    status = validation.require_choice(
        _text_field(record, "status", "active") or "active",
        "status",
        vocab.REQUIREMENT_STATUSES,
    )
    min_count = _optional_int_field(record, "min_count")
    created = scheduling.create_requirement(
        store,
        actor,
        code=_text_field(record, "code"),
        zone_code=_text_field(record, "zone_code"),
        role=_text_field(record, "role"),
        min_count=1 if min_count is None else min_count,
        weekdays=_weekdays_field(record),
        starts_on=_optional_text_field(record, "starts_on"),
        ends_on=_optional_text_field(record, "ends_on"),
        start_time=_text_field(record, "start_time", "08:00") or "08:00",
        end_time=_text_field(record, "end_time", "16:00") or "16:00",
        priority=_text_field(record, "priority", "normal") or "normal",
        notes=_text_field(record, "notes"),
    )
    if status != "active":
        return scheduling.set_requirement_status(store, actor, str(created["code"]), status)
    return created


def _import_asset(store: Store, actor: str, record: dict[str, object]) -> dict[str, object]:
    validation.reject_unknown_fields(record, ASSET_FIELDS, "asset record")
    status = _text_field(record, "status", "in_service") or "in_service"
    if status != "in_service":
        # Quarantine, retirement, and disposal are audited transitions
        # with their own evidence; import must not fabricate them.
        raise ValidationError(
            f"asset status {status!r} cannot be imported; only in_service assets "
            "import, and lifecycle changes go through their own commands",
            code="asset_status_not_importable",
        )
    salvage = _optional_int_field(record, "salvage_cents")
    warranty = _optional_int_field(record, "warranty_months")
    return assets.create_asset(
        store,
        actor,
        code=_text_field(record, "code"),
        name=_text_field(record, "name"),
        kind=_optional_text_field(record, "kind"),
        manufacturer=_text_field(record, "manufacturer"),
        model=_text_field(record, "model"),
        serial_number=_text_field(record, "serial_number"),
        acquired_on=_text_field(record, "acquired_on"),
        purchase_cost_cents=_required_int_field(record, "purchase_cost_cents"),
        salvage_cents=0 if salvage is None else salvage,
        useful_life_months=_required_int_field(record, "useful_life_months"),
        depreciation_method=_text_field(record, "depreciation_method", "straight_line")
        or "straight_line",
        warranty_months=12 if warranty is None else warranty,
        equipment_code=_optional_text_field(record, "equipment_code"),
        zone_code=_optional_text_field(record, "zone_code"),
        notes=_text_field(record, "notes"),
    )


def _terrain_common(record: dict[str, object]) -> dict[str, str]:
    """The code/zone/name/kind head every terrain register row shares."""
    return {
        "code": _text_field(record, "code"),
        "zone_code": _text_field(record, "zone_code"),
        "name": _text_field(record, "name"),
        "kind": _text_field(record, "kind"),
    }


def _import_segment(store: Store, actor: str, record: dict[str, object]) -> dict[str, object]:
    validation.reject_unknown_fields(record, SEGMENT_FIELDS, "segment record")
    status = _text_field(record, "status", "ok") or "ok"
    if status != "ok":
        raise ValidationError(
            f"segment status {status!r} cannot be imported; only ok segments "
            "import, and repair state is earned through boundary checks",
            code="segment_status_not_importable",
        )
    interval = _optional_int_field(record, "check_interval_days")
    return _boundary.create_segment(
        store,
        actor,
        **_terrain_common(record),
        length_m=_required_int_field(record, "length_m"),
        check_interval_days=7 if interval is None else interval,
        installed_on=_optional_text_field(record, "installed_on"),
        notes=_text_field(record, "notes"),
    )


def _import_feature(store: Store, actor: str, record: dict[str, object]) -> dict[str, object]:
    validation.reject_unknown_fields(record, FEATURE_FIELDS, "feature record")
    status = _text_field(record, "status", "open") or "open"
    if status != "open":
        raise ValidationError(
            f"feature status {status!r} cannot be imported; only open features "
            "import, and closure state is earned through inspections",
            code="feature_status_not_importable",
        )
    return _features.create_feature(
        store,
        actor,
        **_terrain_common(record),
        difficulty=_text_field(record, "difficulty", "medium") or "medium",
        size_m=_required_int_field(record, "size_m"),
        built_on=_optional_text_field(record, "built_on"),
        notes=_text_field(record, "notes"),
    )


def _bool_field(record: dict[str, object], field: str) -> bool:
    value = record.get(field, False)
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("true", "false", "1", "0", ""):
        return value.strip().lower() in ("true", "1")
    raise ValidationError(f"{field} must be a boolean, got {value!r}", code="invalid_type")


def _import_checkin(store: Store, actor: str, record: dict[str, object]) -> dict[str, object]:
    validation.reject_unknown_fields(record, CHECKIN_FIELDS, "check-in record")
    created = _wellness.submit_checkin(
        store,
        actor,
        member_code=_text_field(record, "member_code"),
        on_date=_optional_text_field(record, "on_date"),
        sleep_minutes=_required_int_field(record, "sleep_minutes"),
        fatigue=_required_int_field(record, "fatigue"),
        soreness=_required_int_field(record, "soreness"),
        illness=_bool_field(record, "illness"),
        notes=_text_field(record, "notes"),
    )
    # Check-ins are keyed by member and date, not a human code; the
    # import report names the row the same way operators refer to it.
    created["code"] = f"{created['member_code']}@{created['on_date']}"
    return created


def _import_standdown(store: Store, actor: str, record: dict[str, object]) -> dict[str, object]:
    validation.reject_unknown_fields(record, STANDDOWN_FIELDS, "stand-down record")
    status = _text_field(record, "status", "active") or "active"
    if status != "active" or _optional_text_field(record, "cleared_by_code"):
        raise ValidationError(
            f"stand-down status {status!r} cannot be imported; only active orders "
            "import, and clearing is a lead decision with its own command",
            code="standdown_status_not_importable",
        )
    return _standdowns.create_standdown(
        store,
        actor,
        code=_text_field(record, "code"),
        member_code=_text_field(record, "member_code"),
        ordered_by_code=_text_field(record, "ordered_by_code"),
        starts_on=_text_field(record, "starts_on"),
        ends_on=_text_field(record, "ends_on"),
        reason=_text_field(record, "reason"),
        notes=_text_field(record, "notes"),
    )


def _import_action(store: Store, actor: str, record: dict[str, object]) -> dict[str, object]:
    validation.reject_unknown_fields(record, ACTION_FIELDS, "action record")
    status = _text_field(record, "status", "open") or "open"
    if status != "open" or _text_field(record, "evidence"):
        raise ValidationError(
            f"action status {status!r} cannot be imported; only open actions "
            "import, and completion evidence is recorded through advance",
            code="action_status_not_importable",
        )
    return _actions.create_action(
        store,
        actor,
        code=_text_field(record, "code"),
        debrief_code=_text_field(record, "debrief_code"),
        title=_text_field(record, "title"),
        owner_code=_text_field(record, "owner_code"),
        due_on=_text_field(record, "due_on"),
        priority=_text_field(record, "priority", "normal") or "normal",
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
    "requirements": _import_requirement,
    "assets": _import_asset,
    "segments": _import_segment,
    "features": _import_feature,
    "checkins": _import_checkin,
    "standdowns": _import_standdown,
    "actions": _import_action,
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
