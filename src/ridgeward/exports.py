"""Record exports as JSON or CSV, one kind at a time.

Export field sets double as the import contract: an exported file can
be edited and imported back, so both sides read the same tuples here.
"""

from __future__ import annotations

import csv
import io
import json
import os
import sqlite3
from collections.abc import Callable
from pathlib import Path

from ridgeward import (
    assets,
    billing,
    debrief_actions,
    debrief_lessons,
    debriefs,
    equipment,
    error_journal,
    exposure,
    fleet,
    forecast,
    materials,
    members,
    patients,
    permits,
    safety,
    scheduling,
    standdowns,
    teams,
    telemetry,
    terrain_boundary,
    terrain_features,
    terrain_repairs,
    training,
    volunteers,
    weather_alerts,
    wellness,
    zones,
)
from ridgeward.errors import ValidationError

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
    "permits",
    "bulletins",
    "requirements",
    "assets",
    "segments",
    "features",
    "debriefs",
    "actions",
    "standdowns",
    "checkins",
    "repairs",
    "lessons",
    "exposure",
    "errors",
)

MEMBER_FIELDS = ("code", "name", "role", "status", "phone", "email", "joined_on", "notes")

ZONE_FIELDS = ("code", "name", "kind", "difficulty", "status", "elevation_m", "notes")

EQUIPMENT_FIELDS = ("code", "name", "kind", "zone_code", "serial", "last_checked_on")

TEAM_FIELDS = ("code", "name", "kind", "status", "zone_code", "notes")

COURSE_FIELDS = ("code", "title", "certification_kind", "duration_minutes", "provider")

STATION_FIELDS = (
    "code",
    "name",
    "zone_code",
    "elevation_m",
    "status",
    "installed_on",
    "notes",
)

VEHICLE_FIELDS = (
    "code",
    "name",
    "kind",
    "status",
    "odometer_km",
    "engine_hours",
    "acquired_on",
    "notes",
)

VOLUNTEER_FIELDS = (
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


# Bulletin exports are the public record as published: author and
# reviewer codes, the validity window, and the overall danger with its
# label. Ratings, problems, and evidence stay in the bulletin detail;
# a bulletin is never imported back, because publication is a reviewed
# act, not a row copy.
_BULLETIN_FIELDS_TEXT = (
    "code region_code author_code reviewer_code valid_from valid_until "
    "status headline summary no_problem_statement overall_danger "
    "danger_label supersedes_code superseded_by_code published_at notes"
)
BULLETIN_FIELDS: tuple[str, ...] = tuple(_BULLETIN_FIELDS_TEXT.split())

# Requirement weekdays export as the same comma list the CLI accepts,
# so a weekday requirement round-trips through import unchanged; a
# date-range requirement exports empty weekdays with its two dates.
_REQUIREMENT_FIELDS_TEXT = (
    "code zone_code role min_count weekdays starts_on ends_on start_time "
    "end_time priority status notes"
)
REQUIREMENT_FIELDS: tuple[str, ...] = tuple(_REQUIREMENT_FIELDS_TEXT.split())

# Asset exports carry the register inputs plus lifecycle status. Only
# in-service assets import back: quarantine, retirement, and disposal
# are audited transitions, and import refuses to fabricate them.
_ASSET_FIELDS_TEXT = (
    "code name kind manufacturer model serial_number acquired_on "
    "purchase_cost_cents salvage_cents useful_life_months "
    "depreciation_method warranty_months equipment_code zone_code status "
    "notes"
)
ASSET_FIELDS: tuple[str, ...] = tuple(_ASSET_FIELDS_TEXT.split())

# Terrain exports carry the register inputs plus earned status. Only
# an ok segment / open feature imports back: needs-repair, closed,
# maintenance, and retired are earned through checks, inspections,
# and closures, and import refuses to fabricate them.
_SEGMENT_FIELDS_TEXT = (
    "code zone_code name kind length_m status check_interval_days installed_on notes"
)
SEGMENT_FIELDS: tuple[str, ...] = tuple(_SEGMENT_FIELDS_TEXT.split())

_FEATURE_FIELDS_TEXT = "code zone_code name kind difficulty status built_on size_m notes"
FEATURE_FIELDS: tuple[str, ...] = tuple(_FEATURE_FIELDS_TEXT.split())

# Debrief, action, stand-down, and check-in exports are the record as
# it stands. None imports back: each is a workflow outcome with its
# own gates (independence, quorum, evidence, lead authority), not a
# row copy.
_DEBRIEF_FIELDS_TEXT = (
    "code incident_code facilitator_code scheduled_at status summary "
    "held_at closed_at lesson_count action_count open_action_count"
)
DEBRIEF_FIELDS: tuple[str, ...] = tuple(_DEBRIEF_FIELDS_TEXT.split())

_ACTION_FIELDS_TEXT = (
    "code debrief_code incident_code title owner_code due_on priority status completed_on evidence"
)
ACTION_FIELDS: tuple[str, ...] = tuple(_ACTION_FIELDS_TEXT.split())

_STANDDOWN_FIELDS_TEXT = (
    "code member_code ordered_by_code starts_on ends_on reason status "
    "cleared_by_code cleared_on notes"
)
STANDDOWN_FIELDS: tuple[str, ...] = tuple(_STANDDOWN_FIELDS_TEXT.split())

_CHECKIN_FIELDS_TEXT = "member_code on_date sleep_minutes fatigue soreness illness notes"
CHECKIN_FIELDS: tuple[str, ...] = tuple(_CHECKIN_FIELDS_TEXT.split())

_REPAIR_FIELDS_TEXT = (
    "code segment_code zone_code title assigned_member_code priority "
    "opened_on due_on status completed_on notes"
)
REPAIR_FIELDS: tuple[str, ...] = tuple(_REPAIR_FIELDS_TEXT.split())

_LESSON_FIELDS_TEXT = (
    "id debrief_code incident_code incident_severity category severity "
    "text recorded_by_code created_at"
)
LESSON_FIELDS: tuple[str, ...] = tuple(_LESSON_FIELDS_TEXT.split())

_EXPOSURE_FIELDS_TEXT = (
    "id member_code zone_code kind started_at ended_at minutes altitude_m temperature_c_x10 notes"
)
EXPOSURE_FIELDS: tuple[str, ...] = tuple(_EXPOSURE_FIELDS_TEXT.split())

_ERROR_FIELDS_TEXT = "id at code exit_code command actor message"
ERROR_FIELDS: tuple[str, ...] = tuple(_ERROR_FIELDS_TEXT.split())


# Kinds that export as one list call projected onto a field tuple.
# Kinds with reshaping logic keep explicit branches below.
_ListRows = Callable[[sqlite3.Connection], list[dict[str, object]]]
_PROJECTED: dict[str, tuple[_ListRows, tuple[str, ...]]] = {
    "teams": (teams.list_teams, TEAM_FIELDS),
    "courses": (training.list_courses, COURSE_FIELDS),
    "stations": (telemetry.list_stations, STATION_FIELDS),
    "vehicles": (fleet.list_vehicles, VEHICLE_FIELDS),
    "volunteers": (volunteers.list_volunteers, VOLUNTEER_FIELDS),
    "bulletins": (forecast.list_bulletins, BULLETIN_FIELDS),
    "assets": (assets.list_assets, ASSET_FIELDS),
    "segments": (terrain_boundary.list_segments, SEGMENT_FIELDS),
    "features": (terrain_features.list_features, FEATURE_FIELDS),
    "debriefs": (debriefs.list_debriefs, DEBRIEF_FIELDS),
    "actions": (debrief_actions.list_actions, ACTION_FIELDS),
    "standdowns": (standdowns.list_standdowns, STANDDOWN_FIELDS),
    "repairs": (terrain_repairs.list_repairs, REPAIR_FIELDS),
    "lessons": (debrief_lessons.list_lessons, LESSON_FIELDS),
    "exposure": (exposure.list_exposure, EXPOSURE_FIELDS),
}


def export_records(conn: sqlite3.Connection, kind: str) -> list[dict[str, object]]:
    projected = _PROJECTED.get(kind)
    if projected is not None:
        list_rows, fields = projected
        rows = list_rows(conn)
        return [{field: row[field] for field in fields} for row in rows]
    if kind == "members":
        rows = members.list_members(conn, limit=100000)
        return [{field: row[field] for field in MEMBER_FIELDS} for row in rows]
    if kind == "zones":
        rows = zones.list_zones(conn, limit=100000)
        return [{field: row[field] for field in ZONE_FIELDS} for row in rows]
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
    if kind == "patients":
        return patients.list_patients(conn)
    if kind == "materials":
        return materials.list_stock(conn)
    if kind == "signs":
        return safety.list_signs(conn)
    if kind == "invoices":
        return billing.list_invoices(conn)
    if kind == "permits":
        return permits.list_permits(conn)
    if kind == "alerts":
        return weather_alerts.list_alerts(conn)
    if kind == "requirements":
        exported: list[dict[str, object]] = []
        for row in scheduling.list_requirements(conn):
            record = {field: row[field] for field in REQUIREMENT_FIELDS}
            weekdays = row["weekdays"]
            record["weekdays"] = ",".join(weekdays) if isinstance(weekdays, list) else ""
            exported.append(record)
        return exported
    if kind == "errors":
        rows = error_journal.list_events(conn, limit=error_journal.MAX_LIMIT)
        return [{field: row[field] for field in ERROR_FIELDS} for row in rows]
    if kind == "checkins":
        rows = wellness.list_checkins(conn, from_on="1970-01-01")
        return [{field: row[field] for field in CHECKIN_FIELDS} for row in rows]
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


def write_export(path: Path, text: str) -> None:
    """Write an export file owner-only, like the database and backups.

    Exports can carry patient and invoice records, so a new file is
    created 0600 and an existing file is tightened to 0600 before the
    contents land in it.
    """
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            fd = -1
            handle.write(text)
    finally:
        if fd >= 0:
            os.close(fd)
