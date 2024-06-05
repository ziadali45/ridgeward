"""Export rendering: projection, JSON/CSV text, owner-only writes.

The kind table and field tuples live in ``exports`` and
``export_fields``; this module projects register rows onto their
export fields (set fields as the comma lists the CLI accepts),
renders JSON or CSV, and writes the file owner-only, like the
database and backups.
"""

from __future__ import annotations

import csv
import io
import json
import os
from pathlib import Path

from ridgeward import (
    billing,
    equipment,
    error_journal,
    materials,
    members,
    patients,
    permits,
    records,
    safety,
    weather_alerts,
    wellness,
    zones,
)
from ridgeward.errors import ValidationError
from ridgeward.export_fields import CHECKIN_FIELDS, ERROR_FIELDS, MEMBER_FIELDS, ZONE_FIELDS
from ridgeward.exports import _KINDS, EXPORT_KINDS
from ridgeward.member_certifications import list_certifications


def _project(row: dict[str, object], fields: tuple[str, ...]) -> dict[str, object]:
    """One register row on its export fields.

    Set fields (weekdays, allergens, contraindications,
    qualifications) travel as the comma lists the CLI accepts and
    the importer reads back, so they join here once for every
    kind instead of each kind reshaping its own sets.
    """
    record: dict[str, object] = {}
    for field in fields:
        value = row[field]
        record[field] = ",".join(value) if isinstance(value, list) else value
    return record


def export_records(conn: records.Connection, kind: str) -> list[dict[str, object]]:
    projected = _KINDS.get(kind)
    if projected is not None:
        list_rows, fields = projected
        return [_project(row, fields) for row in list_rows(conn)]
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
        return list_certifications(conn)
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
    if kind == "errors":
        rows = error_journal.list_events(conn, limit=error_journal.MAX_LIMIT)
        return [{field: row[field] for field in ERROR_FIELDS} for row in rows]
    if kind == "checkins":
        rows = wellness.list_checkins(conn, from_on="1970-01-01")
        return [{field: row[field] for field in CHECKIN_FIELDS} for row in rows]
    raise ValidationError(
        f"kind must be one of {', '.join(EXPORT_KINDS)}, got {kind!r}", code="invalid_choice"
    )


def export_json(conn: records.Connection, kind: str) -> str:
    payload = {"kind": kind, "records": export_records(conn, kind)}
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def export_csv(conn: records.Connection, kind: str) -> str:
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
