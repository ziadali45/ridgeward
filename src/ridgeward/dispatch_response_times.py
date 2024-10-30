"""Dispatch response-time performance report.

Split from ``dispatch_reports``: team load stays there,
while assigned-to-on-scene percentiles against the stated
target -- the speed half of dispatch performance -- read
on their own.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab


def elapsed_minutes(earlier: str, later: str) -> int:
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
        minutes = elapsed_minutes(str(row["assigned_at"]), str(row["on_scene_at"]))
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
