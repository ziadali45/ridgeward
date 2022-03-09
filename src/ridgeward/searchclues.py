"""Search clues: finds logged against an operation and its areas."""

from __future__ import annotations

import sqlite3

from ridgeward import audit, members, records, searchareas, searchops, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_datetime, now_utc, parse_datetime
from ridgeward.validation import optional_text, require_choice, require_text

_CLUE_SELECT = (
    "SELECT c.*, o.code AS operation_code, a.code AS area_code, "
    "m.code AS reported_by_member_code FROM search_clues c "
    "JOIN search_operations o ON o.id = c.operation_id "
    "LEFT JOIN search_areas a ON a.id = c.area_id "
    "LEFT JOIN members m ON m.id = c.reported_by_member_id "
)
_CLUE_FIELDS = (
    "id",
    "operation_code",
    "area_code",
    "kind",
    "significance",
    "found_at",
    "location",
    "description",
    "reported_by_member_code",
    "verified",
)


def _clue_dict(row: sqlite3.Row) -> dict[str, object]:
    result = records.row_dict(row, _CLUE_FIELDS)
    result["verified"] = bool(result["verified"])
    return result


def record_clue(
    store: Store,
    actor: str,
    *,
    operation_code: str,
    kind: str,
    description: str,
    area_code: str | None = None,
    significance: str = "low",
    found_at: str | None = None,
    location: str = "",
    reported_by_member_code: str | None = None,
    verified: bool = False,
) -> dict[str, object]:
    clean_kind = require_choice(kind, "kind", vocab.CLUE_KINDS)
    clean_significance = require_choice(significance, "significance", vocab.CLUE_SIGNIFICANCE)
    clean_description = require_text(description, "description", max_length=1000)
    clean_location = optional_text(location, "location", max_length=200)
    when = parse_datetime(found_at, "found_at") if found_at else now_utc()
    if when > now_utc():
        raise ValidationError("found_at must not be in the future", code="date_in_future")
    with store.write_transaction():
        operation = searchops.get_operation(store.conn, operation_code)
        if operation["status"] in ("completed", "cancelled"):
            raise ConflictError(
                f"search operation {operation['code']} is {operation['status']}",
                code="search_closed",
            )
        area_pk = None
        if area_code:
            area = searchareas.get_area(store.conn, area_code)
            if area["operation_code"] != operation["code"]:
                raise ValidationError(
                    f"area {area['code']} belongs to operation {area['operation_code']}, "
                    f"not {operation['code']}",
                    code="area_operation_mismatch",
                )
            area_pk = records.record_id(area)
        reporter_pk = (
            records.record_id(members.get_member(store.conn, reported_by_member_code))
            if reported_by_member_code
            else None
        )
        cursor = store.conn.execute(
            "INSERT INTO search_clues(operation_id, area_id, kind, significance, "
            "found_at, location, description, reported_by_member_id, verified, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                records.record_id(operation),
                area_pk,
                clean_kind,
                clean_significance,
                format_datetime(when),
                clean_location,
                clean_description,
                reporter_pk,
                1 if verified else 0,
                format_datetime(now_utc()),
            ),
        )
        new_id = int(cursor.lastrowid or 0)
        audit.record(
            store.conn,
            actor,
            "clue",
            "search_operation",
            records.record_id(operation),
            {"code": operation["code"], "kind": clean_kind, "significance": clean_significance},
        )
    return get_clue(store.conn, new_id)


def get_clue(conn: sqlite3.Connection, clue_id: int) -> dict[str, object]:
    row = conn.execute(_CLUE_SELECT + "WHERE c.id = ?", (clue_id,)).fetchone()
    return _clue_dict(row)


def list_clues(
    conn: sqlite3.Connection, operation_code: str, *, significance: str | None = None
) -> list[dict[str, object]]:
    operation = searchops.get_operation(conn, operation_code)
    clean_significance = (
        require_choice(significance, "significance", vocab.CLUE_SIGNIFICANCE)
        if significance
        else None
    )
    rows = conn.execute(
        "SELECT c.*, o.code AS operation_code, a.code AS area_code, "
        "m.code AS reported_by_member_code FROM search_clues c "
        "JOIN search_operations o ON o.id = c.operation_id "
        "LEFT JOIN search_areas a ON a.id = c.area_id "
        "LEFT JOIN members m ON m.id = c.reported_by_member_id "
        "WHERE c.operation_id = ? AND (? IS NULL OR c.significance = ?) "
        "ORDER BY c.found_at, c.id",
        (records.record_id(operation), clean_significance, clean_significance),
    ).fetchall()
    clues = []
    for row in rows:
        clue = records.row_dict(
            row,
            (
                "id",
                "operation_code",
                "area_code",
                "kind",
                "significance",
                "found_at",
                "location",
                "description",
                "reported_by_member_code",
                "verified",
            ),
        )
        clue["verified"] = bool(clue["verified"])
        clues.append(clue)
    return clues
