"""Response teams.

A team may hold only one open dispatch at a time: sending the same crew
to two incidents is exactly the double-booking a dispatcher must never
make silently. Rosters live in ``team_members``.
"""

from __future__ import annotations

from ridgeward import records, validation, vocab, zones
from ridgeward.declared_creates import creator
from ridgeward.errors import ConflictError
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
    prepare=zones.zone_prepare,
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
