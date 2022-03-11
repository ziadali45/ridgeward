"""Search areas: probability, coverage, and team assignment."""

from __future__ import annotations

import sqlite3

from ridgeward import audit, records, searchops, teams, vocab, zones
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_datetime, now_utc
from ridgeward.validation import (
    optional_int,
    optional_text,
    require_choice,
    require_code,
    require_int,
    require_text,
)

_AREA_SELECT = (
    "SELECT a.*, o.code AS operation_code, z.code AS zone_code, "
    "t.code AS assigned_team_code FROM search_areas a "
    "JOIN search_operations o ON o.id = a.operation_id "
    "LEFT JOIN zones z ON z.id = a.zone_id "
    "LEFT JOIN teams t ON t.id = a.assigned_team_id "
)
_AREA_FIELDS = (
    "id",
    "code",
    "operation_code",
    "zone_code",
    "name",
    "method",
    "status",
    "priority",
    "probability_percent",
    "coverage_percent",
    "assigned_team_code",
    "notes",
)


def get_area(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _AREA_SELECT + "WHERE a.code = ?", code, "search area", "search_area_not_found"
    )
    return records.row_dict(row, _AREA_FIELDS)


def create_area(
    store: Store,
    actor: str,
    *,
    code: str,
    operation_code: str,
    name: str,
    zone_code: str | None = None,
    method: str = "grid",
    priority: int = 3,
    probability_percent: int = 0,
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "search area code")
    clean_name = require_text(name, "name", max_length=120)
    clean_method = require_choice(method, "method", vocab.SEARCH_METHODS)
    clean_priority = require_int(priority, "priority", minimum=1, maximum=5)
    clean_probability = require_int(
        probability_percent, "probability_percent", minimum=0, maximum=100
    )
    clean_notes = optional_text(notes, "notes")
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        operation = searchops.get_operation(store.conn, operation_code)
        if operation["status"] in ("completed", "cancelled"):
            raise ConflictError(
                f"search operation {operation['code']} is {operation['status']}",
                code="search_closed",
            )
        zone_pk = zones.zone_id(store.conn, zone_code) if zone_code else None
        records.ensure_code_available(
            store.conn, "search_areas", clean_code, "search area", "duplicate_search_area_code"
        )
        total = store.conn.execute(
            "SELECT COALESCE(SUM(probability_percent), 0) AS total FROM search_areas "
            "WHERE operation_id = ? AND status != 'excluded'",
            (records.record_id(operation),),
        ).fetchone()
        if int(total["total"]) + clean_probability > 100:
            raise ValidationError(
                f"area probabilities would total {int(total['total']) + clean_probability}%, "
                "over 100%",
                code="probability_over_100",
            )
        cursor = store.conn.execute(
            "INSERT INTO search_areas(code, operation_id, zone_id, name, method, status, "
            "priority, probability_percent, coverage_percent, notes, created_at, "
            "updated_at) VALUES (?, ?, ?, ?, ?, 'pending', ?, ?, 0, ?, ?, ?)",
            (
                clean_code,
                records.record_id(operation),
                zone_pk,
                clean_name,
                clean_method,
                clean_priority,
                clean_probability,
                clean_notes,
                stamp,
                stamp,
            ),
        )
        audit.record(
            store.conn,
            actor,
            "create",
            "search_area",
            int(cursor.lastrowid or 0),
            {"code": clean_code, "operation": operation["code"]},
        )
    return get_area(store.conn, clean_code)


def assign_area(store: Store, actor: str, *, area_code: str, team_code: str) -> dict[str, object]:
    with store.write_transaction():
        area = get_area(store.conn, area_code)
        if area["status"] != "pending":
            raise ConflictError(
                f"search area {area['code']} is {area['status']} and cannot be assigned",
                code="area_not_assignable",
            )
        team = teams.get_team(store.conn, team_code)
        if team["status"] not in ("active", "standby"):
            raise ConflictError(
                f"team {team['code']} is {team['status']} and cannot search",
                code="team_not_dispatchable",
            )
        store.conn.execute(
            "UPDATE search_areas SET status = 'assigned', assigned_team_id = ?, "
            "updated_at = ? WHERE id = ?",
            (records.record_id(team), format_datetime(now_utc()), records.record_id(area)),
        )
        audit.record(
            store.conn,
            actor,
            "assign",
            "search_area",
            records.record_id(area),
            {"code": area["code"], "team": team["code"]},
        )
    return get_area(store.conn, area_code)


def advance_area(
    store: Store,
    actor: str,
    code: str,
    new_status: str,
    *,
    coverage_percent: int | None = None,
    note: str = "",
) -> dict[str, object]:
    clean_status = require_choice(new_status, "status", vocab.SEARCH_AREA_STATUSES)
    clean_coverage = optional_int(coverage_percent, "coverage_percent", minimum=0, maximum=100)
    clean_note = optional_text(note, "note", max_length=1000)
    with store.write_transaction():
        area = get_area(store.conn, code)
        current = str(area["status"])
        records.require_transition(
            vocab.SEARCH_AREA_TRANSITIONS, current, clean_status, "search area", str(area["code"])
        )
        if clean_status == "assigned" and current == "pending":
            raise ConflictError(
                "assign a team with 'search area-assign' instead", code="team_required"
            )
        coverage = int(str(area["coverage_percent"]))
        if clean_coverage is not None:
            if clean_coverage < coverage:
                raise ValidationError(
                    f"coverage cannot go backwards from {coverage}% to {clean_coverage}%",
                    code="coverage_regressed",
                )
            coverage = clean_coverage
        if clean_status == "cleared":
            coverage = 100
        if clean_status == "excluded" and not clean_note:
            raise ValidationError("excluding an area requires --note", code="missing_field")
        team_pk = None if clean_status == "pending" else "keep"
        if team_pk is None:
            store.conn.execute(
                "UPDATE search_areas SET status = ?, coverage_percent = ?, "
                "assigned_team_id = NULL, updated_at = ? WHERE id = ?",
                (clean_status, coverage, format_datetime(now_utc()), records.record_id(area)),
            )
        else:
            store.conn.execute(
                "UPDATE search_areas SET status = ?, coverage_percent = ?, "
                "updated_at = ? WHERE id = ?",
                (clean_status, coverage, format_datetime(now_utc()), records.record_id(area)),
            )
        audit.record(
            store.conn,
            actor,
            "status",
            "search_area",
            records.record_id(area),
            {"code": area["code"], "from": current, "to": clean_status, "coverage": coverage},
        )
    return get_area(store.conn, code)


def list_areas(
    conn: sqlite3.Connection,
    *,
    operation_code: str | None = None,
    status: str | None = None,
) -> list[dict[str, object]]:
    operation_pk = (
        records.record_id(searchops.get_operation(conn, operation_code)) if operation_code else None
    )
    clean_status = require_choice(status, "status", vocab.SEARCH_AREA_STATUSES) if status else None
    rows = conn.execute(
        _AREA_SELECT + "WHERE (? IS NULL OR a.operation_id = ?) AND (? IS NULL OR a.status = ?) "
        "ORDER BY a.priority, a.code",
        (operation_pk, operation_pk, clean_status, clean_status),
    ).fetchall()
    return [records.row_dict(row, _AREA_FIELDS) for row in rows]
