"""Dispatch assignments of response teams to incidents.

One open dispatch per team, enforced inside the write transaction.
The dispatch lifecycle is an explicit state machine; every
transition stamps its time and appends to the incident timeline so the
rescue record reads as one story.
"""

from __future__ import annotations

import sqlite3

from ridgeward import audit, incidents, teams, vocab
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
)

_DISPATCH_SELECT = (
    "SELECT d.*, i.code AS incident_code, t.code AS team_code "
    "FROM dispatch_assignments d JOIN incidents i ON i.id = d.incident_id "
    "JOIN teams t ON t.id = d.team_id "
)
_OPEN = "('assigned', 'en_route', 'on_scene', 'returning')"


def _dispatch_dict(row: sqlite3.Row) -> dict[str, object]:
    fields = (
        "id",
        "code",
        "incident_code",
        "team_code",
        "status",
        "assigned_at",
        "en_route_at",
        "on_scene_at",
        "completed_at",
        "notes",
    )
    return {field: row[field] for field in fields}


def get_dispatch(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    normalized = require_code(code, "dispatch code")
    row = conn.execute(_DISPATCH_SELECT + "WHERE d.code = ?", (normalized,)).fetchone()
    if row is None:
        raise NotFoundError(f"no dispatch with code {normalized}", code="dispatch_not_found")
    return _dispatch_dict(row)


def assign_team(
    store: Store,
    actor: str,
    *,
    code: str,
    incident_code: str,
    team_code: str,
    assigned_at: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "dispatch code")
    when = parse_datetime(assigned_at, "assigned_at") if assigned_at else now_utc()
    clean_notes = optional_text(notes, "notes")
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        incident = incidents.get_incident(store.conn, incident_code)
        if incident["status"] in ("resolved", "cancelled"):
            raise ConflictError(
                f"incident {incident['code']} is {incident['status']} and takes no dispatch",
                code="incident_terminal",
            )
        if when < parse_stored_datetime(str(incident["reported_at"])):
            raise ValidationError(
                "assigned_at must not precede the incident report", code="date_before_report"
            )
        team = teams.get_team(store.conn, team_code)
        if team["status"] not in ("active", "standby"):
            raise ConflictError(
                f"team {team['code']} is {team['status']} and cannot be dispatched",
                code="team_not_dispatchable",
            )
        if int(str(team["member_count"])) == 0:
            raise ConflictError(f"team {team['code']} has no active members", code="team_empty")
        existing = store.conn.execute(
            "SELECT id FROM dispatch_assignments WHERE code = ?", (clean_code,)
        ).fetchone()
        if existing is not None:
            raise DuplicateError(
                f"dispatch code {clean_code} already exists", code="duplicate_dispatch_code"
            )
        busy = store.conn.execute(
            f"SELECT code, incident_id FROM dispatch_assignments "
            f"WHERE team_id = ? AND status IN {_OPEN}",
            (team["id"],),
        ).fetchone()
        if busy is not None:
            raise ConflictError(
                f"team {team['code']} already holds open dispatch {busy['code']}",
                code="team_busy",
            )
        cursor = store.conn.execute(
            "INSERT INTO dispatch_assignments(code, incident_id, team_id, status, "
            "assigned_at, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, 'assigned', ?, ?, ?, ?)",
            (
                clean_code,
                incident["id"],
                team["id"],
                format_datetime(when),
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
            "team_dispatched",
            f"team {team['code']} dispatched ({clean_code})",
        )
        audit.record(
            store.conn,
            actor,
            "assign",
            "dispatch",
            new_id,
            {"code": clean_code, "incident": incident["code"], "team": team["code"]},
        )
    return get_dispatch(store.conn, clean_code)


def advance_dispatch(
    store: Store,
    actor: str,
    code: str,
    new_status: str,
    *,
    at: str | None = None,
    note: str = "",
) -> dict[str, object]:
    clean_status = require_choice(new_status, "status", vocab.DISPATCH_STATUSES)
    clean_note = optional_text(note, "note", max_length=1000)
    when = parse_datetime(at, "at") if at else now_utc()
    stamp_column = {
        "en_route": "en_route_at",
        "on_scene": "on_scene_at",
        "completed": "completed_at",
        "cancelled": "completed_at",
    }.get(clean_status)
    with store.write_transaction():
        dispatch = get_dispatch(store.conn, code)
        current = str(dispatch["status"])
        allowed = vocab.DISPATCH_TRANSITIONS[current]
        if clean_status not in allowed:
            raise StateTransitionError(
                f"dispatch {dispatch['code']} cannot move from {current} to "
                f"{clean_status}; allowed: {', '.join(allowed) or 'none (terminal)'}"
            )
        assigned = parse_stored_datetime(str(dispatch["assigned_at"]))
        if when < assigned:
            raise ValidationError(
                "transition time must not precede assigned_at", code="date_before_report"
            )
        if stamp_column is not None:
            store.conn.execute(
                f"UPDATE dispatch_assignments SET status = ?, {stamp_column} = ?, "
                "updated_at = ? WHERE id = ?",
                (clean_status, format_datetime(when), format_datetime(now_utc()), dispatch["id"]),
            )
        else:
            store.conn.execute(
                "UPDATE dispatch_assignments SET status = ?, updated_at = ? WHERE id = ?",
                (clean_status, format_datetime(now_utc()), dispatch["id"]),
            )
        incident = incidents.get_incident(store.conn, str(dispatch["incident_code"]))
        incidents.record_event(
            store.conn,
            int(str(incident["id"])),
            actor,
            f"dispatch_{clean_status}",
            clean_note or f"team {dispatch['team_code']} {clean_status}",
        )
        audit.record(
            store.conn,
            actor,
            "status",
            "dispatch",
            int(str(dispatch["id"])),
            {"code": dispatch["code"], "from": current, "to": clean_status},
        )
    return get_dispatch(store.conn, code)


def list_dispatches(
    conn: sqlite3.Connection,
    *,
    incident_code: str | None = None,
    team_code: str | None = None,
    status: str | None = None,
) -> list[dict[str, object]]:
    incident_pk = (
        int(str(incidents.get_incident(conn, incident_code)["id"])) if incident_code else None
    )
    team_pk = int(str(teams.get_team(conn, team_code)["id"])) if team_code else None
    clean_status = require_choice(status, "status", vocab.DISPATCH_STATUSES) if status else None
    rows = conn.execute(
        _DISPATCH_SELECT
        + "WHERE (? IS NULL OR d.incident_id = ?) AND (? IS NULL OR d.team_id = ?) "
        "AND (? IS NULL OR d.status = ?) ORDER BY d.assigned_at, d.code",
        (incident_pk, incident_pk, team_pk, team_pk, clean_status, clean_status),
    ).fetchall()
    return [_dispatch_dict(row) for row in rows]


def dispatch_summary(conn: sqlite3.Connection) -> dict[str, object]:
    """Open dispatches, mutual-aid pipeline, and response-time average."""
    by_status = conn.execute(
        "SELECT status, COUNT(*) AS n FROM dispatch_assignments GROUP BY status ORDER BY status"
    ).fetchall()
    response = conn.execute(
        "SELECT AVG((julianday(on_scene_at) - julianday(assigned_at)) * 24 * 60) "
        "AS avg_minutes, COUNT(on_scene_at) AS reached FROM dispatch_assignments "
        "WHERE on_scene_at IS NOT NULL"
    ).fetchone()
    mutual = conn.execute(
        "SELECT status, COUNT(*) AS n FROM mutual_aid_requests GROUP BY status ORDER BY status"
    ).fetchall()
    avg = response["avg_minutes"]
    return {
        "dispatches_by_status": {row["status"]: row["n"] for row in by_status},
        "open_dispatches": sum(
            int(row["n"]) for row in by_status if row["status"] in vocab.OPEN_DISPATCH_STATUSES
        ),
        "reached_on_scene": response["reached"],
        "avg_response_minutes": round(avg, 1) if avg is not None else None,
        "mutual_aid_by_status": {row["status"]: row["n"] for row in mutual},
    }
