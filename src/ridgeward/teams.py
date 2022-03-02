"""Response teams and their rosters.

A team may hold only one open dispatch at a time: sending the same crew
to two incidents is exactly the double-booking a dispatcher must never
make silently. Team roles carry certification requirements checked on
the joining date, mirroring shift assignment rules.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import audit, members, vocab, zones
from ridgeward.errors import (
    CertificationError,
    ConflictError,
    DuplicateError,
    NotFoundError,
    ValidationError,
)
from ridgeward.store import Store
from ridgeward.timeutil import (
    format_datetime,
    now_utc,
    parse_date,
    today_utc,
)
from ridgeward.validation import optional_text, require_choice, require_code, require_text

_TEAM_SELECT = (
    "SELECT t.*, z.code AS zone_code, "
    "(SELECT COUNT(*) FROM team_members tm WHERE tm.team_id = t.id "
    " AND tm.status = 'active') AS member_count "
    "FROM teams t LEFT JOIN zones z ON z.id = t.zone_id "
)


def _team_dict(row: sqlite3.Row) -> dict[str, object]:
    return {
        "id": row["id"],
        "code": row["code"],
        "name": row["name"],
        "kind": row["kind"],
        "status": row["status"],
        "zone_code": row["zone_code"],
        "member_count": row["member_count"],
        "notes": row["notes"],
    }


def get_team(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    normalized = require_code(code, "team code")
    row = conn.execute(_TEAM_SELECT + "WHERE t.code = ?", (normalized,)).fetchone()
    if row is None:
        raise NotFoundError(f"no team with code {normalized}", code="team_not_found")
    return _team_dict(row)


def create_team(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    status: str = "standby",
    zone_code: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "team code")
    clean_name = require_text(name, "name", max_length=120)
    clean_kind = require_choice(kind, "kind", vocab.TEAM_KINDS)
    clean_status = require_choice(status, "status", vocab.TEAM_STATUSES)
    clean_notes = optional_text(notes, "notes")
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code) if zone_code else None
        existing = store.conn.execute(
            "SELECT id FROM teams WHERE code = ?", (clean_code,)
        ).fetchone()
        if existing is not None:
            raise DuplicateError(
                f"team code {clean_code} already exists", code="duplicate_team_code"
            )
        cursor = store.conn.execute(
            "INSERT INTO teams(code, name, kind, status, zone_id, notes, created_at, "
            "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (clean_code, clean_name, clean_kind, clean_status, zone_pk, clean_notes, stamp, stamp),
        )
        audit.record(
            store.conn, actor, "create", "team", int(cursor.lastrowid or 0), {"code": clean_code}
        )
    return get_team(store.conn, clean_code)


def set_team_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = require_choice(status, "status", vocab.TEAM_STATUSES)
    with store.write_transaction():
        team = get_team(store.conn, code)
        if team["status"] == clean_status:
            raise ValidationError(
                f"team {team['code']} is already {clean_status}", code="no_changes"
            )
        if clean_status in ("off_duty", "disbanded"):
            open_dispatch = store.conn.execute(
                "SELECT code FROM dispatch_assignments WHERE team_id = ? "
                "AND status IN ('assigned', 'en_route', 'on_scene', 'returning')",
                (team["id"],),
            ).fetchone()
            if open_dispatch is not None:
                raise ConflictError(
                    f"team {team['code']} holds open dispatch {open_dispatch['code']} "
                    f"and cannot go {clean_status}",
                    code="team_dispatched",
                )
        store.conn.execute(
            "UPDATE teams SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, format_datetime(now_utc()), team["id"]),
        )
        audit.record(
            store.conn,
            actor,
            "status",
            "team",
            int(str(team["id"])),
            {"code": team["code"], "from": team["status"], "to": clean_status},
        )
    return get_team(store.conn, code)


def list_teams(
    conn: sqlite3.Connection, *, status: str | None = None, kind: str | None = None
) -> list[dict[str, object]]:
    clean_status = require_choice(status, "status", vocab.TEAM_STATUSES) if status else None
    clean_kind = require_choice(kind, "kind", vocab.TEAM_KINDS) if kind else None
    rows = conn.execute(
        _TEAM_SELECT
        + "WHERE (? IS NULL OR t.status = ?) AND (? IS NULL OR t.kind = ?) ORDER BY t.code",
        (clean_status, clean_status, clean_kind, clean_kind),
    ).fetchall()
    return [_team_dict(row) for row in rows]


def team_roster(conn: sqlite3.Connection, team_code: str) -> list[dict[str, object]]:
    team = get_team(conn, team_code)
    rows = conn.execute(
        "SELECT m.code AS member_code, m.name AS member_name, tm.team_role, tm.status, "
        "tm.joined_at, tm.left_at FROM team_members tm "
        "JOIN members m ON m.id = tm.member_id WHERE tm.team_id = ? "
        "ORDER BY tm.status, tm.team_role, m.code",
        (team["id"],),
    ).fetchall()
    return [dict(row) for row in rows]


def add_team_member(
    store: Store,
    actor: str,
    *,
    team_code: str,
    member_code: str,
    team_role: str,
    on_date: str | None = None,
) -> dict[str, object]:
    clean_role = require_choice(team_role, "team_role", vocab.TEAM_MEMBER_ROLES)
    joining: date = parse_date(on_date, "on_date") if on_date else today_utc()
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        team = get_team(store.conn, team_code)
        if team["status"] == "disbanded":
            raise ConflictError(f"team {team['code']} is disbanded", code="team_disbanded")
        member = members.get_member(store.conn, member_code)
        if member["status"] != "active":
            raise ConflictError(
                f"member {member['code']} is {member['status']}, not active",
                code="member_not_active",
            )
        held = members.valid_certification_kinds(store.conn, int(str(member["id"])), joining)
        missing = [
            kind for kind in vocab.TEAM_ROLE_REQUIRED_CERTIFICATIONS[clean_role] if kind not in held
        ]
        if missing:
            raise CertificationError(
                f"member {member['code']} lacks valid {', '.join(missing)} "
                f"certification on {joining.isoformat()} for team role {clean_role}"
            )
        existing = store.conn.execute(
            "SELECT id, status FROM team_members WHERE team_id = ? AND member_id = ?",
            (team["id"], member["id"]),
        ).fetchone()
        if existing is not None and existing["status"] == "active":
            raise DuplicateError(
                f"member {member['code']} is already on team {team['code']}",
                code="duplicate_team_member",
            )
        if existing is not None:
            store.conn.execute(
                "UPDATE team_members SET team_role = ?, status = 'active', joined_at = ?, "
                "left_at = NULL WHERE id = ?",
                (clean_role, stamp, existing["id"]),
            )
            row_id = int(existing["id"])
        else:
            cursor = store.conn.execute(
                "INSERT INTO team_members(team_id, member_id, team_role, status, joined_at) "
                "VALUES (?, ?, ?, 'active', ?)",
                (team["id"], member["id"], clean_role, stamp),
            )
            row_id = int(cursor.lastrowid or 0)
        audit.record(
            store.conn,
            actor,
            "add_member",
            "team",
            int(str(team["id"])),
            {"team": team["code"], "member": member["code"], "role": clean_role},
        )
    return {
        "id": row_id,
        "team_code": team["code"],
        "member_code": member["code"],
        "team_role": clean_role,
        "status": "active",
    }


def remove_team_member(
    store: Store, actor: str, *, team_code: str, member_code: str
) -> dict[str, object]:
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        team = get_team(store.conn, team_code)
        member = members.get_member(store.conn, member_code)
        row = store.conn.execute(
            "SELECT id, status, team_role FROM team_members WHERE team_id = ? AND member_id = ?",
            (team["id"], member["id"]),
        ).fetchone()
        if row is None or row["status"] != "active":
            raise NotFoundError(
                f"member {member['code']} is not an active member of team {team['code']}",
                code="team_member_not_found",
            )
        store.conn.execute(
            "UPDATE team_members SET status = 'removed', left_at = ? WHERE id = ?",
            (stamp, row["id"]),
        )
        audit.record(
            store.conn,
            actor,
            "remove_member",
            "team",
            int(str(team["id"])),
            {"team": team["code"], "member": member["code"]},
        )
        role = str(row["team_role"])
    return {
        "team_code": team["code"],
        "member_code": member["code"],
        "team_role": role,
        "status": "removed",
    }
