"""Dispatch team-load report.

dispatch assigns teams and drives the lifecycle; this module
reads the assignment record back -- how load spread across
teams over a window. Response-time percentiles live in
``dispatch_response_times``."""

from __future__ import annotations

from ridgeward import records, timeutil, vocab
from ridgeward.dispatch_response_times import elapsed_minutes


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
    bounds = timeutil.window_bounds(from_at, to_at)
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
            entry["response_minutes_total"] = int(
                str(entry["response_minutes_total"])
            ) + elapsed_minutes(str(row["assigned_at"]), str(row["on_scene_at"]))
            if status == "completed" and row["completed_at"]:
                entry["scene_minutes_total"] = int(
                    str(entry["scene_minutes_total"])
                ) + elapsed_minutes(str(row["on_scene_at"]), str(row["completed_at"]))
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
