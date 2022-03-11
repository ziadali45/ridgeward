"""Search operations: areas, assignments, clues, and coverage tracking.

Each area carries a probability-of-area estimate and a coverage
percentage; the operation summary weights coverage by probability so a
cleared low-probability area cannot masquerade as a thorough search.
An operation completes only when every area is cleared or excluded.
"""

from __future__ import annotations

import sqlite3

from ridgeward import audit, incidents, members, records, vocab
from ridgeward.errors import CertificationError, ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_datetime, now_utc, parse_datetime
from ridgeward.validation import (
    optional_text,
    require_choice,
    require_code,
)

_OP_SELECT = (
    "SELECT o.*, lead.code AS lead_member_code, i.code AS incident_code, "
    "(SELECT COUNT(*) FROM search_areas a WHERE a.operation_id = o.id) AS area_count, "
    "(SELECT COUNT(*) FROM search_areas a WHERE a.operation_id = o.id "
    " AND a.status IN ('cleared', 'excluded')) AS areas_done "
    "FROM search_operations o JOIN members lead ON lead.id = o.lead_member_id "
    "LEFT JOIN incidents i ON i.id = o.incident_id "
)
_OP_FIELDS = (
    "id",
    "code",
    "incident_code",
    "lead_member_code",
    "status",
    "subject_description",
    "started_at",
    "ended_at",
    "area_count",
    "areas_done",
    "notes",
)


def get_operation(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _OP_SELECT + "WHERE o.code = ?", code, "search operation", "search_op_not_found"
    )
    return records.row_dict(row, _OP_FIELDS)


def create_operation(
    store: Store,
    actor: str,
    *,
    code: str,
    lead_member_code: str,
    incident_code: str | None = None,
    subject_description: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "search operation code")
    clean_subject = optional_text(subject_description, "subject_description", max_length=1000)
    clean_notes = optional_text(notes, "notes")
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        lead = members.get_member(store.conn, lead_member_code)
        if lead["status"] != "active":
            raise ConflictError(
                f"member {lead['code']} is {lead['status']}, not active",
                code="member_not_active",
            )
        held = members.valid_certification_kinds(
            store.conn, records.record_id(lead), now_utc().date()
        )
        if "patrol" not in held:
            raise CertificationError(f"search lead {lead['code']} lacks valid patrol certification")
        incident_pk = (
            records.record_id(incidents.get_incident(store.conn, incident_code))
            if incident_code
            else None
        )
        records.ensure_code_available(
            store.conn,
            "search_operations",
            clean_code,
            "search operation",
            "duplicate_search_op_code",
        )
        cursor = store.conn.execute(
            "INSERT INTO search_operations(code, incident_id, lead_member_id, status, "
            "subject_description, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, 'planning', ?, ?, ?, ?)",
            (
                clean_code,
                incident_pk,
                records.record_id(lead),
                clean_subject,
                clean_notes,
                stamp,
                stamp,
            ),
        )
        audit.record(
            store.conn,
            actor,
            "create",
            "search_operation",
            int(cursor.lastrowid or 0),
            {"code": clean_code, "lead": lead["code"]},
        )
    return get_operation(store.conn, clean_code)


def advance_operation(
    store: Store,
    actor: str,
    code: str,
    new_status: str,
    *,
    at: str | None = None,
    note: str = "",
) -> dict[str, object]:
    clean_status = require_choice(new_status, "status", vocab.SEARCH_STATUSES)
    clean_note = optional_text(note, "note", max_length=1000)
    when = parse_datetime(at, "at") if at else now_utc()
    with store.write_transaction():
        operation = get_operation(store.conn, code)
        current = str(operation["status"])
        records.require_transition(
            vocab.SEARCH_TRANSITIONS,
            current,
            clean_status,
            "search operation",
            str(operation["code"]),
        )
        if clean_status == "active" and int(str(operation["area_count"])) == 0:
            raise ConflictError(
                f"search operation {operation['code']} has no areas to search",
                code="no_search_areas",
            )
        if clean_status == "completed":
            open_areas = int(str(operation["area_count"])) - int(str(operation["areas_done"]))
            if open_areas > 0:
                raise ConflictError(
                    f"search operation {operation['code']} still has {open_areas} "
                    "area(s) neither cleared nor excluded",
                    code="areas_open",
                )
        if clean_status == "cancelled" and not clean_note:
            raise ValidationError(
                "cancelling a search operation requires --note", code="missing_field"
            )
        started_at = operation["started_at"]
        if clean_status == "active" and started_at is None:
            started_at = format_datetime(when)
        ended_at = (
            format_datetime(when)
            if clean_status in ("completed", "cancelled")
            else operation["ended_at"]
        )
        notes = operation["notes"]
        if clean_note:
            notes = f"{notes}\n{clean_note}".strip() if notes else clean_note
        store.conn.execute(
            "UPDATE search_operations SET status = ?, started_at = ?, ended_at = ?, "
            "notes = ?, updated_at = ? WHERE id = ?",
            (
                clean_status,
                started_at,
                ended_at,
                notes,
                format_datetime(now_utc()),
                records.record_id(operation),
            ),
        )
        audit.record(
            store.conn,
            actor,
            "status",
            "search_operation",
            records.record_id(operation),
            {"code": operation["code"], "from": current, "to": clean_status},
        )
    return get_operation(store.conn, code)


def list_operations(
    conn: sqlite3.Connection, *, status: str | None = None
) -> list[dict[str, object]]:
    clean_status = require_choice(status, "status", vocab.SEARCH_STATUSES) if status else None
    rows = conn.execute(
        _OP_SELECT + "WHERE (? IS NULL OR o.status = ?) ORDER BY o.code",
        (clean_status, clean_status),
    ).fetchall()
    return [records.row_dict(row, _OP_FIELDS) for row in rows]


def operation_summary(conn: sqlite3.Connection, operation_code: str) -> dict[str, object]:
    operation = get_operation(conn, operation_code)
    weighted = conn.execute(
        "SELECT COALESCE(SUM(probability_percent), 0) AS probability, "
        "COALESCE(SUM(probability_percent * coverage_percent), 0) AS weighted "
        "FROM search_areas WHERE operation_id = ? AND status != 'excluded'",
        (records.record_id(operation),),
    ).fetchone()
    probability = int(weighted["probability"])
    weighted_coverage = round(int(weighted["weighted"]) / probability, 1) if probability else 0.0
    by_status = conn.execute(
        "SELECT status, COUNT(*) AS n FROM search_areas WHERE operation_id = ? "
        "GROUP BY status ORDER BY status",
        (records.record_id(operation),),
    ).fetchall()
    clues = conn.execute(
        "SELECT significance, COUNT(*) AS n FROM search_clues WHERE operation_id = ? "
        "GROUP BY significance ORDER BY significance",
        (records.record_id(operation),),
    ).fetchall()
    return {
        "operation_code": operation["code"],
        "status": operation["status"],
        "areas_by_status": {row["status"]: row["n"] for row in by_status},
        "probability_total_percent": probability,
        "weighted_coverage_percent": weighted_coverage,
        "clues_by_significance": {row["significance"]: row["n"] for row in clues},
    }
