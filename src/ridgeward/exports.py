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
from pathlib import Path

from ridgeward import (
    assets,
    billing,
    equipment,
    fleet,
    forecast,
    materials,
    members,
    patients,
    permits,
    safety,
    scheduling,
    teams,
    telemetry,
    training,
    volunteers,
    weather_alerts,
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


def export_records(conn: sqlite3.Connection, kind: str) -> list[dict[str, object]]:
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
    if kind == "teams":
        rows = teams.list_teams(conn)
        return [{field: row[field] for field in TEAM_FIELDS} for row in rows]
    if kind == "patients":
        return patients.list_patients(conn)
    if kind == "courses":
        rows = training.list_courses(conn)
        return [{field: row[field] for field in COURSE_FIELDS} for row in rows]
    if kind == "materials":
        return materials.list_stock(conn)
    if kind == "stations":
        rows = telemetry.list_stations(conn)
        return [{field: row[field] for field in STATION_FIELDS} for row in rows]
    if kind == "vehicles":
        rows = fleet.list_vehicles(conn)
        return [{field: row[field] for field in VEHICLE_FIELDS} for row in rows]
    if kind == "volunteers":
        rows = volunteers.list_volunteers(conn)
        return [{field: row[field] for field in VOLUNTEER_FIELDS} for row in rows]
    if kind == "signs":
        return safety.list_signs(conn)
    if kind == "invoices":
        return billing.list_invoices(conn)
    if kind == "permits":
        return permits.list_permits(conn)
    if kind == "alerts":
        return weather_alerts.list_alerts(conn)
    if kind == "bulletins":
        rows = forecast.list_bulletins(conn)
        return [{field: row[field] for field in BULLETIN_FIELDS} for row in rows]
    if kind == "requirements":
        exported: list[dict[str, object]] = []
        for row in scheduling.list_requirements(conn):
            record = {field: row[field] for field in REQUIREMENT_FIELDS}
            weekdays = row["weekdays"]
            record["weekdays"] = ",".join(weekdays) if isinstance(weekdays, list) else ""
            exported.append(record)
        return exported
    if kind == "assets":
        rows = assets.list_assets(conn)
        return [{field: row[field] for field in ASSET_FIELDS} for row in rows]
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
