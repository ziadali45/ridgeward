"""Dispatch assignments of response teams to incidents.

One open dispatch per team, enforced inside the write transaction.
The dispatch lifecycle is an explicit state machine; every
transition stamps its time and appends to the incident timeline so the
rescue record reads as one story.
"""

from __future__ import annotations

from ridgeward import incidents, records, teams, timeutil, validation, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_DISPATCH_SELECT = (
    "SELECT d.*, i.code AS incident_code, t.code AS team_code "
    "FROM dispatch_assignments d JOIN incidents i ON i.id = d.incident_id "
    "JOIN teams t ON t.id = d.team_id "
)
_OPEN = "('assigned', 'en_route', 'on_scene', 'returning')"


def _dispatch_dict(row: records.Row) -> dict[str, object]:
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


def get_dispatch(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _DISPATCH_SELECT + "WHERE d.code = ?", code, "dispatch", "dispatch_not_found"
    )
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
    clean_code = validation.require_code(code, "dispatch code")
    when = (
        timeutil.parse_datetime(assigned_at, "assigned_at") if assigned_at else timeutil.now_utc()
    )
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        incident = incidents.require_open_incident(store.conn, incident_code, "dispatch")
        if when < timeutil.parse_stored_datetime(str(incident["reported_at"])):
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
        records.ensure_code_available(
            store.conn, "dispatch_assignments", clean_code, "dispatch", "duplicate_dispatch_code"
        )
        busy = store.conn.execute(
            f"SELECT code, incident_id FROM dispatch_assignments "
            f"WHERE team_id = ? AND status IN {_OPEN}",
            (team["id"],),
        ).fetchone()
        if busy is not None:
            raise ConflictError(
                f"team {team['code']} already holds open dispatch {busy['code']}", code="team_busy"
            )
        store.insert_audited(
            actor,
            "assign",
            "dispatch",
            "INSERT INTO dispatch_assignments(code, incident_id, team_id, status, "
            "assigned_at, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, 'assigned', ?, ?, ?, ?)",
            (
                clean_code,
                incident["id"],
                team["id"],
                timeutil.format_datetime(when),
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "incident": incident["code"], "team": team["code"]},
        )
        incidents.record_event(
            store.conn,
            records.record_id(incident),
            actor,
            "team_dispatched",
            f"team {team['code']} dispatched ({clean_code})",
        )
    return get_dispatch(store.conn, clean_code)


def advance_dispatch(
    store: Store, actor: str, code: str, new_status: str, *, at: str | None = None, note: str = ""
) -> dict[str, object]:
    clean_status = validation.require_choice(new_status, "status", vocab.DISPATCH_STATUSES)
    clean_note = validation.optional_text(note, "note", max_length=1000)
    when = timeutil.parse_datetime(at, "at") if at else timeutil.now_utc()
    stamp_column = {
        "en_route": "en_route_at",
        "on_scene": "on_scene_at",
        "completed": "completed_at",
        "cancelled": "completed_at",
    }.get(clean_status)
    with store.write_transaction():
        dispatch = get_dispatch(store.conn, code)
        current = str(dispatch["status"])
        records.require_transition(
            vocab.DISPATCH_TRANSITIONS, current, clean_status, "dispatch", str(dispatch["code"])
        )
        assigned = timeutil.parse_stored_datetime(str(dispatch["assigned_at"]))
        if when < assigned:
            raise ValidationError(
                "transition time must not precede assigned_at", code="date_before_report"
            )
        if stamp_column is not None:
            store.conn.execute(
                f"UPDATE dispatch_assignments SET status = ?, {stamp_column} = ?, "
                "updated_at = ? WHERE id = ?",
                (
                    clean_status,
                    timeutil.format_datetime(when),
                    timeutil.now_stamp(),
                    dispatch["id"],
                ),
            )
        else:
            store.conn.execute(
                "UPDATE dispatch_assignments SET status = ?, updated_at = ? WHERE id = ?",
                (clean_status, timeutil.now_stamp(), dispatch["id"]),
            )
        incident = incidents.get_incident(store.conn, str(dispatch["incident_code"]))
        incidents.record_event(
            store.conn,
            records.record_id(incident),
            actor,
            f"dispatch_{clean_status}",
            clean_note or f"team {dispatch['team_code']} {clean_status}",
        )
        store.audit(
            actor,
            "status",
            "dispatch",
            records.record_id(dispatch),
            {"code": dispatch["code"], "from": current, "to": clean_status},
        )
    return get_dispatch(store.conn, code)


def list_dispatches(
    conn: records.Connection,
    *,
    incident_code: str | None = None,
    team_code: str | None = None,
    status: str | None = None,
) -> list[dict[str, object]]:
    incident_pk = incidents.incident_id(conn, incident_code)
    team_pk = int(str(teams.get_team(conn, team_code)["id"])) if team_code else None
    clean_status = validation.optional_choice(status, "status", vocab.DISPATCH_STATUSES)
    rows = conn.execute(
        _DISPATCH_SELECT
        + "WHERE (? IS NULL OR d.incident_id = ?) AND (? IS NULL OR d.team_id = ?) "
        "AND (? IS NULL OR d.status = ?) ORDER BY d.assigned_at, d.code",
        (incident_pk, incident_pk, team_pk, team_pk, clean_status, clean_status),
    ).fetchall()
    return [_dispatch_dict(row) for row in rows]


def dispatch_summary(conn: records.Connection) -> dict[str, object]:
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


def dispatch_load(
    conn: records.Connection,
    *,
    from_at: str | None = None,
    to_at: str | None = None,
) -> dict[str, object]:
    """Per-team dispatch load in a window, for load balancing.

    Every team appears, including idle ones -- a balancing report
    that hides the rested crew is useless. The window keys on
    ``assigned_at``, half-open. Response minutes are assigned to
    on-scene; scene minutes are on-scene to completed. Shares are
    hundredths of a percent of all dispatches in the window.
    ``load_spread`` is busiest minus quietest dispatch count among
    dispatchable (active/standby) teams.
    """
    start = timeutil.parse_datetime(from_at, "from") if from_at else None
    finish = timeutil.parse_datetime(to_at, "to") if to_at else None
    if start is not None and finish is not None and finish <= start:
        raise ValidationError("--to must be after --from", code="invalid_window")
    bounds = (
        timeutil.format_datetime(start) if start else None,
        timeutil.format_datetime(finish) if finish else None,
    )
    rows = conn.execute(
        "SELECT t.code AS team_code, t.kind, t.status, d.status AS dispatch_status, "
        "d.assigned_at, d.on_scene_at, d.completed_at FROM teams t "
        "LEFT JOIN dispatch_assignments d ON d.team_id = t.id "
        "AND (? IS NULL OR d.assigned_at >= ?) AND (? IS NULL OR d.assigned_at < ?) "
        "ORDER BY t.code, d.assigned_at",
        (bounds[0], bounds[0], bounds[1], bounds[1]),
    ).fetchall()
    teams_load: dict[str, dict[str, object]] = {}
    for row in rows:
        entry = teams_load.setdefault(
            str(row["team_code"]),
            {
                "team_code": row["team_code"],
                "kind": row["kind"],
                "status": row["status"],
                "dispatches": 0,
                "open": 0,
                "completed": 0,
                "cancelled": 0,
                "response_minutes_total": 0,
                "response_samples": 0,
                "scene_minutes_total": 0,
            },
        )
        if row["dispatch_status"] is None:
            continue
        entry["dispatches"] = int(str(entry["dispatches"])) + 1
        status = str(row["dispatch_status"])
        if status in vocab.OPEN_DISPATCH_STATUSES:
            entry["open"] = int(str(entry["open"])) + 1
        elif status in ("completed", "cancelled"):
            entry[status] = int(str(entry[status])) + 1
        if row["on_scene_at"]:
            entry["response_samples"] = int(str(entry["response_samples"])) + 1
            entry["response_minutes_total"] = int(str(entry["response_minutes_total"])) + _minutes(
                str(row["assigned_at"]), str(row["on_scene_at"])
            )
            if status == "completed" and row["completed_at"]:
                entry["scene_minutes_total"] = int(str(entry["scene_minutes_total"])) + _minutes(
                    str(row["on_scene_at"]), str(row["completed_at"])
                )
    total = sum(int(str(entry["dispatches"])) for entry in teams_load.values())
    load_rows: list[dict[str, object]] = []
    for entry in teams_load.values():
        samples = int(str(entry["response_samples"]))
        load_rows.append(
            {
                **entry,
                "share_pct_x100": round(10000 * int(str(entry["dispatches"])) / total)
                if total
                else 0,
                "avg_response_minutes_x100": round(
                    100 * int(str(entry["response_minutes_total"])) / samples
                )
                if samples
                else None,
                "idle": int(str(entry["dispatches"])) == 0,
            }
        )
    load_rows.sort(key=lambda item: (-int(str(item["dispatches"])), str(item["team_code"])))
    dispatchable = [
        int(str(entry["dispatches"]))
        for entry in load_rows
        if entry["status"] in ("active", "standby")
    ]
    return {
        "from_at": bounds[0],
        "to_at": bounds[1],
        "total_dispatches": total,
        "teams": load_rows,
        "idle_teams": [entry["team_code"] for entry in load_rows if entry["idle"]],
        "busiest_team": load_rows[0]["team_code"] if load_rows and total else None,
        "load_spread": (max(dispatchable) - min(dispatchable)) if dispatchable else 0,
    }


def _minutes(earlier: str, later: str) -> int:
    delta = timeutil.parse_stored_datetime(later) - timeutil.parse_stored_datetime(earlier)
    return int(delta.total_seconds() // 60)


def response_times(
    conn: records.Connection,
    *,
    target_minutes: int = 20,
    from_at: str | None = None,
    to_at: str | None = None,
) -> dict[str, object]:
    """Assigned-to-on-scene minutes against a target, by severity.

    Only dispatches that reached the scene count; a cancelled
    dispatch that never arrived is not a fast response. The p90
    is nearest-rank: the value at rank ``ceil(0.9 * n)`` in the
    sorted list, so it is always a response that really happened.
    A breach is strictly over target. Answers negative while any
    breach exists.
    """
    target = validation.require_int(target_minutes, "target_minutes", minimum=1, maximum=1440)
    start = timeutil.parse_datetime(from_at, "from") if from_at else None
    finish = timeutil.parse_datetime(to_at, "to") if to_at else None
    if start is not None and finish is not None and finish <= start:
        raise ValidationError("--to must be after --from", code="invalid_window")
    bounds = (
        timeutil.format_datetime(start) if start else None,
        timeutil.format_datetime(finish) if finish else None,
    )
    rows = conn.execute(
        "SELECT d.code AS dispatch_code, i.code AS incident_code, i.severity, "
        "t.code AS team_code, d.assigned_at, d.on_scene_at FROM dispatch_assignments d "
        "JOIN incidents i ON i.id = d.incident_id JOIN teams t ON t.id = d.team_id "
        "WHERE d.on_scene_at IS NOT NULL "
        "AND (? IS NULL OR d.assigned_at >= ?) AND (? IS NULL OR d.assigned_at < ?) "
        "ORDER BY d.assigned_at, d.code",
        (bounds[0], bounds[0], bounds[1], bounds[1]),
    ).fetchall()
    samples: list[dict[str, object]] = []
    for row in rows:
        minutes = _minutes(str(row["assigned_at"]), str(row["on_scene_at"]))
        samples.append(
            {
                "dispatch_code": row["dispatch_code"],
                "incident_code": row["incident_code"],
                "severity": row["severity"],
                "team_code": row["team_code"],
                "response_minutes": minutes,
                "breach": minutes > target,
            }
        )
    by_severity: dict[str, dict[str, object]] = {}
    for severity in vocab.INCIDENT_SEVERITIES:
        values = sorted(
            int(str(s["response_minutes"])) for s in samples if s["severity"] == severity
        )
        if not values:
            continue
        rank = -(-9 * len(values) // 10)  # ceil(0.9n) without floats
        by_severity[severity] = {
            "samples": len(values),
            "avg_minutes_x100": round(100 * sum(values) / len(values)),
            "median_minutes": values[(len(values) - 1) // 2],
            "p90_minutes": values[rank - 1],
            "max_minutes": values[-1],
            "breaches": sum(1 for value in values if value > target),
        }
    breaches = [sample for sample in samples if sample["breach"]]
    breaches.sort(
        key=lambda item: (-int(str(item["response_minutes"])), str(item["dispatch_code"]))
    )
    return {
        "target_minutes": target,
        "from_at": bounds[0],
        "to_at": bounds[1],
        "samples": len(samples),
        "within_target": len(samples) - len(breaches),
        "within_target_pct_x100": round(10000 * (len(samples) - len(breaches)) / len(samples))
        if samples
        else 0,
        "breach_count": len(breaches),
        "by_severity": by_severity,
        "breaches": breaches,
    }
