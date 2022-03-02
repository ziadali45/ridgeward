"""Mutual-aid requests: outside agencies supporting an incident."""

from __future__ import annotations

import sqlite3

from ridgeward import audit, incidents, vocab
from ridgeward.errors import (
    ConflictError,
    DuplicateError,
    NotFoundError,
    StateTransitionError,
    ValidationError,
)
from ridgeward.store import Store
from ridgeward.timeutil import format_datetime, now_utc, parse_datetime, parse_stored_datetime
from ridgeward.validation import (
    optional_text,
    require_choice,
    require_code,
    require_int,
    require_text,
)

_MUTUAL_SELECT = (
    "SELECT m.*, i.code AS incident_code FROM mutual_aid_requests m "
    "JOIN incidents i ON i.id = m.incident_id "
)


def _mutual_dict(row: sqlite3.Row) -> dict[str, object]:
    fields = (
        "id",
        "code",
        "incident_code",
        "agency",
        "kind",
        "requested_count",
        "status",
        "requested_at",
        "needed_by",
        "notes",
    )
    return {field: row[field] for field in fields}


def get_mutual_aid(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    normalized = require_code(code, "mutual aid code")
    row = conn.execute(_MUTUAL_SELECT + "WHERE m.code = ?", (normalized,)).fetchone()
    if row is None:
        raise NotFoundError(
            f"no mutual aid request with code {normalized}", code="mutual_aid_not_found"
        )
    return _mutual_dict(row)


def request_mutual_aid(
    store: Store,
    actor: str,
    *,
    code: str,
    incident_code: str,
    agency: str,
    kind: str,
    requested_count: int = 1,
    needed_by: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "mutual aid code")
    clean_agency = require_text(agency, "agency", max_length=120)
    clean_kind = require_choice(kind, "kind", vocab.MUTUAL_AID_KINDS)
    clean_count = require_int(requested_count, "requested_count", minimum=1, maximum=500)
    needed = parse_datetime(needed_by, "needed_by") if needed_by else None
    clean_notes = optional_text(notes, "notes")
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        incident = incidents.get_incident(store.conn, incident_code)
        if incident["status"] in ("resolved", "cancelled"):
            raise ConflictError(
                f"incident {incident['code']} is {incident['status']} and takes no mutual aid",
                code="incident_terminal",
            )
        if needed is not None and needed < parse_stored_datetime(str(incident["reported_at"])):
            raise ValidationError(
                "needed_by must not precede the incident report", code="date_before_report"
            )
        existing = store.conn.execute(
            "SELECT id FROM mutual_aid_requests WHERE code = ?", (clean_code,)
        ).fetchone()
        if existing is not None:
            raise DuplicateError(
                f"mutual aid code {clean_code} already exists",
                code="duplicate_mutual_aid_code",
            )
        cursor = store.conn.execute(
            "INSERT INTO mutual_aid_requests(code, incident_id, agency, kind, "
            "requested_count, status, requested_at, needed_by, notes, created_at, "
            "updated_at) VALUES (?, ?, ?, ?, ?, 'requested', ?, ?, ?, ?, ?)",
            (
                clean_code,
                incident["id"],
                clean_agency,
                clean_kind,
                clean_count,
                stamp,
                format_datetime(needed) if needed else None,
                clean_notes,
                stamp,
                stamp,
            ),
        )
        new_id = int(cursor.lastrowid or 0)
        incidents.record_event(
            store.conn,
            int(str(incident["id"])),
            actor,
            "mutual_aid_requested",
            f"{clean_kind} x{clean_count} from {clean_agency} ({clean_code})",
        )
        audit.record(
            store.conn,
            actor,
            "request",
            "mutual_aid",
            new_id,
            {"code": clean_code, "incident": incident["code"], "agency": clean_agency},
        )
    return get_mutual_aid(store.conn, clean_code)


def advance_mutual_aid(
    store: Store, actor: str, code: str, new_status: str, *, note: str = ""
) -> dict[str, object]:
    clean_status = require_choice(new_status, "status", vocab.MUTUAL_AID_STATUSES)
    clean_note = optional_text(note, "note", max_length=1000)
    with store.write_transaction():
        request = get_mutual_aid(store.conn, code)
        current = str(request["status"])
        allowed = vocab.MUTUAL_AID_TRANSITIONS[current]
        if clean_status not in allowed:
            raise StateTransitionError(
                f"mutual aid {request['code']} cannot move from {current} to "
                f"{clean_status}; allowed: {', '.join(allowed) or 'none (terminal)'}"
            )
        store.conn.execute(
            "UPDATE mutual_aid_requests SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, format_datetime(now_utc()), request["id"]),
        )
        incident = incidents.get_incident(store.conn, str(request["incident_code"]))
        incidents.record_event(
            store.conn,
            int(str(incident["id"])),
            actor,
            f"mutual_aid_{clean_status}",
            clean_note or f"{request['agency']} {clean_status}",
        )
        audit.record(
            store.conn,
            actor,
            "status",
            "mutual_aid",
            int(str(request["id"])),
            {"code": request["code"], "from": current, "to": clean_status},
        )
    return get_mutual_aid(store.conn, code)


def list_mutual_aid(
    conn: sqlite3.Connection,
    *,
    incident_code: str | None = None,
    status: str | None = None,
) -> list[dict[str, object]]:
    incident_pk = (
        int(str(incidents.get_incident(conn, incident_code)["id"])) if incident_code else None
    )
    clean_status = require_choice(status, "status", vocab.MUTUAL_AID_STATUSES) if status else None
    rows = conn.execute(
        _MUTUAL_SELECT + "WHERE (? IS NULL OR m.incident_id = ?) AND (? IS NULL OR m.status = ?) "
        "ORDER BY m.requested_at, m.code",
        (incident_pk, incident_pk, clean_status, clean_status),
    ).fetchall()
    return [_mutual_dict(row) for row in rows]
