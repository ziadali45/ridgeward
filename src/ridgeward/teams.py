"""Response teams and their rosters.

A team may hold only one open dispatch at a time: sending the same crew
to two incidents is exactly the double-booking a dispatcher must never
make silently. Team roles carry certification requirements checked on
the joining date, mirroring shift assignment rules.
"""

from __future__ import annotations

from datetime import date

from ridgeward import members, records, timeutil, validation, vocab, zones
from ridgeward.declared_creates import creator
from ridgeward.errors import (
    CertificationError,
    ConflictError,
    DuplicateError,
    NotFoundError,
)
from ridgeward.store import Store

_TEAM_SELECT = (
    "SELECT t.*, z.code AS zone_code, "
    "(SELECT COUNT(*) FROM team_members tm WHERE tm.team_id = t.id "
    " AND tm.status = 'active') AS member_count "
    "FROM teams t LEFT JOIN zones z ON z.id = t.zone_id "
)


def _team_dict(row: records.Row) -> dict[str, object]:
    return records.row_dict(
        row, ("id", "code", "name", "kind", "status", "zone_code", "member_count", "notes")
    )


def get_team(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _TEAM_SELECT + "WHERE t.code = ?", code, label="team", error_code="team_not_found"
    )
    return _team_dict(row)


create_team = creator(
    "teams",
    "team",
    "team",
    "duplicate_team_code",
    get_team,
    (
        ("code", validation.code_field("team code")),
        ("name", validation.text("name", 120)),
        ("kind", validation.choice("kind", vocab.TEAM_KINDS)),
        ("status", validation.choice("status", vocab.TEAM_STATUSES), "standby"),
        ("notes", validation.optional("notes"), ""),
        ("zone_code", None, None),
    ),
    "code name kind status zone_id notes",
    prepare=lambda store, c: c.__setitem__(
        "zone_id", zones.zone_id(store.conn, str(c["zone_code"])) if c.get("zone_code") else None
    ),
)


def _team_guard(store: Store, team: dict[str, object], status: str) -> None:
    if status in ("off_duty", "disbanded"):
        open_dispatch = store.conn.execute(
            "SELECT code FROM dispatch_assignments WHERE team_id = ? "
            "AND status IN ('assigned', 'en_route', 'on_scene', 'returning')",
            (team["id"],),
        ).fetchone()
        if open_dispatch is not None:
            raise ConflictError(
                f"team {team['code']} holds open dispatch {open_dispatch['code']} "
                f"and cannot go {status}",
                code="team_dispatched",
            )


set_team_status = records.status_setter(
    get_team, vocab.TEAM_STATUSES, "teams", "team", "team", guard=_team_guard
)


def list_teams(
    conn: records.Connection, *, status: str | None = None, kind: str | None = None
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.TEAM_STATUSES)
    clean_kind = validation.optional_choice(kind, "kind", vocab.TEAM_KINDS)
    rows = conn.execute(
        _TEAM_SELECT
        + "WHERE (? IS NULL OR t.status = ?) AND (? IS NULL OR t.kind = ?) ORDER BY t.code",
        (clean_status, clean_status, clean_kind, clean_kind),
    ).fetchall()
    return [_team_dict(row) for row in rows]


def team_roster(conn: records.Connection, team_code: str) -> list[dict[str, object]]:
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
    clean_role = validation.require_choice(team_role, "team_role", vocab.TEAM_MEMBER_ROLES)
    joining: date = timeutil.parse_date(on_date, "on_date") if on_date else timeutil.today_utc()
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        team = get_team(store.conn, team_code)
        if team["status"] == "disbanded":
            raise ConflictError(f"team {team['code']} is disbanded", code="team_disbanded")
        member = members.active_member(store.conn, member_code, "member")
        held = members.valid_certification_kinds(store.conn, records.record_id(member), joining)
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
            row_id = records.insert(
                store.conn,
                "INSERT INTO team_members(team_id, member_id, team_role, status, joined_at) "
                "VALUES (?, ?, ?, 'active', ?)",
                (team["id"], member["id"], clean_role, stamp),
            )
        store.audit(
            actor,
            "add_member",
            "team",
            records.record_id(team),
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
    stamp = timeutil.now_stamp()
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
        store.execute_audited(
            actor,
            "remove_member",
            "team",
            records.record_id(team),
            "UPDATE team_members SET status = 'removed', left_at = ? WHERE id = ?",
            (stamp, row["id"]),
            {"team": team["code"], "member": member["code"]},
        )
        role = str(row["team_role"])
    return {
        "team_code": team["code"],
        "member_code": member["code"],
        "team_role": role,
        "status": "removed",
    }
