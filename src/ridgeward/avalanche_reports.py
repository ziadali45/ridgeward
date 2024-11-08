"""Avalanche summary and path history reports.

avalanche records paths and missions; this module reads them
back as the summary and per-path history a duty lead scans."""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab
from ridgeward.avalanche_paths import get_path


def avalanche_summary(conn: records.Connection) -> dict[str, object]:
    by_status = conn.execute(
        "SELECT status, COUNT(*) AS n FROM control_missions GROUP BY status ORDER BY status"
    ).fetchall()
    by_result = conn.execute(
        "SELECT result, COUNT(*) AS n FROM control_missions WHERE result IS NOT NULL "
        "GROUP BY result ORDER BY result"
    ).fetchall()
    releases = conn.execute(
        "SELECT COUNT(*) AS n FROM control_missions "
        "WHERE result IN ('small_release', 'large_release', 'partial_release')"
    ).fetchone()
    low_stock = conn.execute(
        "SELECT code, kind, quantity_on_hand, low_threshold FROM material_stock "
        "WHERE quantity_on_hand <= low_threshold ORDER BY code"
    ).fetchall()
    return {
        "missions_by_status": {row["status"]: row["n"] for row in by_status},
        "missions_by_result": {row["result"]: row["n"] for row in by_result},
        "releases": releases["n"],
        "low_stock": [dict(row) for row in low_stock],
    }


def _path_entry(row: records.Row) -> dict[str, object]:
    """A zeroed history entry for one control path.

    Counters, result tallies, and maxima start empty and
    fold in mission by mission as rows stream past.
    """
    return {
        "path_code": row["path_code"],
        "name": row["name"],
        "status": row["status"],
        "aspect": row["aspect"],
        "zone_code": row["zone_code"],
        "missions": 0,
        "completed": 0,
        "aborted": 0,
        "planned": 0,
        "releases": 0,
        "results": dict.fromkeys(vocab.MISSION_RESULTS, 0),
        "methods": {},
        "max_crown_depth_cm": None,
        "max_release_width_m": None,
        "last_completed_at": None,
        "last_result": None,
    }


def path_history(
    conn: records.Connection,
    *,
    path_code: str | None = None,
    as_of: str | None = None,
    stale_after_days: int = 14,
) -> dict[str, object]:
    """Control history per path: what was done, what released, how long ago.

    Release rate is releases over completed missions in hundredths
    of a percent. A path is stale when its last completed mission
    is at least ``stale_after_days`` before ``as_of`` (or it has
    never completed one and is still active); retired paths are
    listed but never stale. Answers negative while any active
    path is stale.
    """
    threshold = validation.require_int(
        stale_after_days, "stale_after_days", minimum=1, maximum=3650
    )
    moment = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    only_path = records.record_id(get_path(conn, path_code)) if path_code else None
    rows = conn.execute(
        "SELECT p.code AS path_code, p.name, p.status, p.aspect, z.code AS zone_code, "
        "m.status AS mission_status, m.result, m.planned_at, m.completed_at, "
        "m.crown_depth_cm, m.release_width_m, m.method FROM control_paths p "
        "JOIN zones z ON z.id = p.zone_id "
        "LEFT JOIN control_missions m ON m.path_id = p.id "
        "WHERE (? IS NULL OR p.id = ?) ORDER BY p.code, m.planned_at, m.id",
        (only_path, only_path),
    ).fetchall()
    paths: dict[str, dict[str, object]] = {}
    for row in rows:
        entry = paths.setdefault(str(row["path_code"]), _path_entry(row))
        if row["mission_status"] is None:
            continue
        entry["missions"] = int(str(entry["missions"])) + 1
        status = str(row["mission_status"])
        if status in ("completed", "aborted", "planned"):
            entry[status] = int(str(entry[status])) + 1
        methods = records.dict_value(entry["methods"], "methods")
        methods[str(row["method"])] = int(str(methods.get(str(row["method"]), 0))) + 1
        if row["result"]:
            results = records.dict_value(entry["results"], "results")
            results[str(row["result"])] = int(str(results[str(row["result"])])) + 1
            if row["result"] in ("small_release", "large_release", "partial_release"):
                entry["releases"] = int(str(entry["releases"])) + 1
        for key, column in (
            ("max_crown_depth_cm", "crown_depth_cm"),
            ("max_release_width_m", "release_width_m"),
        ):
            if row[column] is not None:
                current = entry[key]
                entry[key] = (
                    max(int(row[column]), int(str(current))) if current else int(row[column])
                )
        if status == "completed" and row["completed_at"]:
            entry["last_completed_at"] = row["completed_at"]
            entry["last_result"] = row["result"]
    history: list[dict[str, object]] = []
    stale_count = 0
    for entry in paths.values():
        completed = int(str(entry["completed"]))
        last = entry["last_completed_at"]
        days_since = (
            (moment - timeutil.parse_stored_datetime(str(last)).date()).days if last else None
        )
        stale = entry["status"] == "active" and (days_since is None or days_since >= threshold)
        stale_count += 1 if stale else 0
        history.append(
            {
                **entry,
                "release_rate_pct_x100": round(10000 * int(str(entry["releases"])) / completed)
                if completed
                else 0,
                "days_since_last_completed": days_since,
                "stale": stale,
            }
        )
    history.sort(key=lambda item: str(item["path_code"]))
    return {
        "as_of": timeutil.format_date(moment),
        "stale_after_days": threshold,
        "paths": history,
        "stale_count": stale_count,
    }
