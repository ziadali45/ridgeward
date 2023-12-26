"""Dispatch reports: team load and response-time performance.

dispatch assigns teams and drives the lifecycle; this module
reads the assignment record back -- how load spread across
teams over a window, and how fast teams reached the scene,
with the target stated beside the measured percentiles."""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab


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
    bounds = timeutil.window_bounds(from_at, to_at)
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
