"""Avalanche control paths and missions (operational records).

A mission lead must hold avalanche_level_2 certification valid on the
planned date. Completing a mission requires a recorded result; aborting
requires a reason. This module records what was done and observed; it
contains no instructions for handling control materials.
"""

from __future__ import annotations

import sqlite3

from ridgeward import audit, members, records, vocab, zones
from ridgeward.errors import CertificationError, ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_datetime, now_utc, parse_datetime, parse_stored_datetime
from ridgeward.validation import (
    optional_int,
    optional_text,
    require_choice,
    require_code,
    require_text,
)

_PATH_SELECT = (
    "SELECT p.*, z.code AS zone_code FROM control_paths p JOIN zones z ON z.id = p.zone_id "
)
_MISSION_SELECT = (
    "SELECT m.*, p.code AS path_code, z.code AS zone_code, "
    "lead.code AS lead_member_code FROM control_missions m "
    "JOIN control_paths p ON p.id = m.path_id "
    "JOIN zones z ON z.id = p.zone_id "
    "JOIN members lead ON lead.id = m.lead_member_id "
)
_PATH_FIELDS = ("id", "code", "zone_code", "name", "status", "aspect", "notes")
_MISSION_FIELDS = (
    "id",
    "code",
    "path_code",
    "zone_code",
    "lead_member_code",
    "method",
    "status",
    "planned_at",
    "started_at",
    "completed_at",
    "result",
    "crown_depth_cm",
    "release_width_m",
    "notes",
)


def get_path(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _PATH_SELECT + "WHERE p.code = ?", code, "control path", "control_path_not_found"
    )
    return records.row_dict(row, _PATH_FIELDS)


def create_path(
    store: Store,
    actor: str,
    *,
    code: str,
    zone_code: str,
    name: str,
    aspect: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "control path code")
    clean_name = require_text(name, "name", max_length=120)
    clean_aspect = optional_text(aspect, "aspect", max_length=40)
    clean_notes = optional_text(notes, "notes")
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code)
        records.ensure_code_available(
            store.conn, "control_paths", clean_code, "control path", "duplicate_control_path_code"
        )
        cursor = store.conn.execute(
            "INSERT INTO control_paths(code, zone_id, name, status, aspect, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, 'active', ?, ?, ?, ?)",
            (clean_code, zone_pk, clean_name, clean_aspect, clean_notes, stamp, stamp),
        )
        audit.record(
            store.conn,
            actor,
            "create",
            "control_path",
            int(cursor.lastrowid or 0),
            {"code": clean_code, "zone": zone_code},
        )
    return get_path(store.conn, clean_code)


def list_paths(
    conn: sqlite3.Connection, *, status: str | None = None, zone_code: str | None = None
) -> list[dict[str, object]]:
    clean_status = require_choice(status, "status", vocab.CONTROL_PATH_STATUSES) if status else None
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    rows = conn.execute(
        _PATH_SELECT
        + "WHERE (? IS NULL OR p.status = ?) AND (? IS NULL OR p.zone_id = ?) ORDER BY p.code",
        (clean_status, clean_status, zone_pk, zone_pk),
    ).fetchall()
    return [records.row_dict(row, _PATH_FIELDS) for row in rows]


def get_mission(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn,
        _MISSION_SELECT + "WHERE m.code = ?",
        code,
        "control mission",
        "control_mission_not_found",
    )
    return records.row_dict(row, _MISSION_FIELDS)


def create_mission(
    store: Store,
    actor: str,
    *,
    code: str,
    path_code: str,
    lead_member_code: str,
    method: str,
    planned_at: str,
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "control mission code")
    clean_method = require_choice(method, "method", vocab.CONTROL_METHODS)
    planned = parse_datetime(planned_at, "planned_at")
    clean_notes = optional_text(notes, "notes")
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        path = get_path(store.conn, path_code)
        if path["status"] != "active":
            raise ConflictError(
                f"control path {path['code']} is {path['status']}", code="path_retired"
            )
        lead = members.get_member(store.conn, lead_member_code)
        if lead["status"] != "active":
            raise ConflictError(
                f"member {lead['code']} is {lead['status']}, not active",
                code="member_not_active",
            )
        held = members.valid_certification_kinds(
            store.conn, records.record_id(lead), planned.date()
        )
        if "avalanche_level_2" not in held:
            raise CertificationError(
                f"mission lead {lead['code']} lacks valid avalanche_level_2 "
                f"certification on {planned.date().isoformat()}"
            )
        records.ensure_code_available(
            store.conn,
            "control_missions",
            clean_code,
            "control mission",
            "duplicate_control_mission_code",
        )
        cursor = store.conn.execute(
            "INSERT INTO control_missions(code, path_id, lead_member_id, method, status, "
            "planned_at, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'planned', ?, ?, ?, ?)",
            (
                clean_code,
                records.record_id(path),
                records.record_id(lead),
                clean_method,
                format_datetime(planned),
                clean_notes,
                stamp,
                stamp,
            ),
        )
        audit.record(
            store.conn,
            actor,
            "create",
            "control_mission",
            int(cursor.lastrowid or 0),
            {"code": clean_code, "path": path["code"], "method": clean_method},
        )
    return get_mission(store.conn, clean_code)


def advance_mission(
    store: Store,
    actor: str,
    code: str,
    new_status: str,
    *,
    at: str | None = None,
    result: str | None = None,
    crown_depth_cm: int | None = None,
    release_width_m: int | None = None,
    note: str = "",
) -> dict[str, object]:
    clean_status = require_choice(new_status, "status", vocab.MISSION_STATUSES)
    clean_result = require_choice(result, "result", vocab.MISSION_RESULTS) if result else None
    clean_crown = optional_int(crown_depth_cm, "crown_depth_cm", minimum=0, maximum=1000)
    clean_width = optional_int(release_width_m, "release_width_m", minimum=0, maximum=100000)
    clean_note = optional_text(note, "note", max_length=1000)
    when = parse_datetime(at, "at") if at else now_utc()
    with store.write_transaction():
        mission = get_mission(store.conn, code)
        current = str(mission["status"])
        records.require_transition(
            vocab.MISSION_TRANSITIONS,
            current,
            clean_status,
            "control mission",
            str(mission["code"]),
        )
        if when < parse_stored_datetime(str(mission["planned_at"])) and clean_status != "aborted":
            raise ValidationError(
                "mission time must not precede planned_at", code="date_before_report"
            )
        if clean_status == "completed" and clean_result is None:
            raise ValidationError("completing a mission requires --result", code="missing_field")
        if clean_status == "aborted" and not clean_note:
            raise ValidationError("aborting a mission requires --note", code="missing_field")
        if clean_result is not None and clean_status != "completed":
            raise ValidationError(
                "a result can only be recorded when completing a mission",
                code="result_too_early",
            )
        started_at = (
            format_datetime(when) if clean_status == "in_progress" else mission["started_at"]
        )
        completed_at = (
            format_datetime(when)
            if clean_status in ("completed", "aborted")
            else mission["completed_at"]
        )
        notes = mission["notes"]
        if clean_note:
            notes = f"{notes}\n{clean_note}".strip() if notes else clean_note
        store.conn.execute(
            "UPDATE control_missions SET status = ?, started_at = ?, completed_at = ?, "
            "result = COALESCE(?, result), crown_depth_cm = COALESCE(?, crown_depth_cm), "
            "release_width_m = COALESCE(?, release_width_m), notes = ?, updated_at = ? "
            "WHERE id = ?",
            (
                clean_status,
                started_at,
                completed_at,
                clean_result,
                clean_crown,
                clean_width,
                notes,
                format_datetime(now_utc()),
                records.record_id(mission),
            ),
        )
        audit.record(
            store.conn,
            actor,
            "status",
            "control_mission",
            records.record_id(mission),
            {"code": mission["code"], "from": current, "to": clean_status, "result": clean_result},
        )
    return get_mission(store.conn, code)


def list_missions(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    path_code: str | None = None,
) -> list[dict[str, object]]:
    clean_status = require_choice(status, "status", vocab.MISSION_STATUSES) if status else None
    path_pk = records.record_id(get_path(conn, path_code)) if path_code else None
    rows = conn.execute(
        _MISSION_SELECT + "WHERE (? IS NULL OR m.status = ?) AND (? IS NULL OR m.path_id = ?) "
        "ORDER BY m.planned_at, m.code",
        (clean_status, clean_status, path_pk, path_pk),
    ).fetchall()
    return [records.row_dict(row, _MISSION_FIELDS) for row in rows]


def avalanche_summary(conn: sqlite3.Connection) -> dict[str, object]:
    by_status = conn.execute(
        "SELECT status, COUNT(*) AS n FROM control_missions GROUP BY status ORDER BY status"
    ).fetchall()
    by_result = conn.execute(
        "SELECT result, COUNT(*) AS n FROM control_missions WHERE result IS NOT NULL "
        "GROUP BY result ORDER BY result"
    ).fetchall()
    releases = conn.execute(
        "SELECT COUNT(*) AS n FROM control_missions "
        "WHERE result IN ('small_release', 'large_release', 'partial_release')"
    ).fetchone()
    low_stock = conn.execute(
        "SELECT code, kind, quantity_on_hand, low_threshold FROM material_stock "
        "WHERE quantity_on_hand <= low_threshold ORDER BY code"
    ).fetchall()
    return {
        "missions_by_status": {row["status"]: row["n"] for row in by_status},
        "missions_by_result": {row["result"]: row["n"] for row in by_result},
        "releases": releases["n"],
        "low_stock": [dict(row) for row in low_stock],
    }
