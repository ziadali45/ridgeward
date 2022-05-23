"""Terrain summary and per-zone readiness.

Readiness answers the morning question per zone: how much of the
boundary is verified ok, how much of the park is open, and what is
blocking. Its exit code goes negative when any open zone has a
needs_repair boundary segment or an overdue boundary check.
"""

from __future__ import annotations

import sqlite3

from ridgeward import terrain_boundary, terrain_common, terrain_features, terrain_repairs, timeutil


def summary(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    when = terrain_common.as_of_date(as_of)
    stamp = timeutil.format_date(when)
    overdue_repairs = terrain_repairs.list_repairs(conn, overdue_only=True, as_of=stamp)
    return {
        "as_of": stamp,
        "segments_by_status": terrain_common.grouped_counts(
            conn, "SELECT status, COUNT(*) FROM boundary_segments GROUP BY status"
        ),
        "segments_by_kind": terrain_common.grouped_counts(
            conn, "SELECT kind, COUNT(*) FROM boundary_segments GROUP BY kind"
        ),
        "boundary_length_m": int(
            conn.execute(
                "SELECT COALESCE(SUM(length_m), 0) FROM boundary_segments WHERE status != 'closed'"
            ).fetchone()[0]
        ),
        "features_by_status": terrain_common.grouped_counts(
            conn, "SELECT status, COUNT(*) FROM terrain_features GROUP BY status"
        ),
        "features_by_kind": terrain_common.grouped_counts(
            conn, "SELECT kind, COUNT(*) FROM terrain_features GROUP BY kind"
        ),
        "open_repairs_by_priority": terrain_common.grouped_counts(
            conn,
            "SELECT priority, COUNT(*) FROM boundary_repairs "
            "WHERE status IN ('open', 'in_progress') GROUP BY priority",
        ),
        "closures_by_status": terrain_common.grouped_counts(
            conn, "SELECT status, COUNT(*) FROM feature_closures GROUP BY status"
        ),
        "overdue_checks": len(terrain_boundary.overdue_checks(conn, as_of=stamp)),
        "overdue_inspections": len(terrain_features.inspections_due(conn, as_of=stamp)),
        "overdue_repairs": len(overdue_repairs),
    }


def readiness(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    when = terrain_common.as_of_date(as_of)
    stamp = timeutil.format_date(when)
    segments = terrain_boundary.list_segments(conn, as_of=stamp)
    features = terrain_features.list_features(conn, as_of=stamp)
    repairs = terrain_repairs.list_repairs(conn, as_of=stamp)
    zone_rows = conn.execute("SELECT code, kind, status FROM zones ORDER BY code").fetchall()
    zones_out: list[dict[str, object]] = []
    failures = 0
    for zone in zone_rows:
        code = str(zone["code"])
        own_segments = [s for s in segments if s["zone_code"] == code]
        own_features = [f for f in features if f["zone_code"] == code]
        issues: list[str] = []
        boundary_blocked = False
        for segment in own_segments:
            if segment["status"] == "needs_repair":
                issues.append(f"segment {segment['code']} needs_repair")
                boundary_blocked = True
            if segment["check_overdue"]:
                issues.append(
                    f"segment {segment['code']} check overdue by {segment['overdue_days']}d"
                )
                boundary_blocked = True
        for repair in repairs:
            if repair["zone_code"] != code or repair["status"] not in (
                "open",
                "in_progress",
            ):
                continue
            if repair["priority"] == "critical":
                issues.append(f"repair {repair['code']} critical open")
            if repair["overdue"]:
                issues.append(f"repair {repair['code']} overdue by {repair['overdue_days']}d")
        for feature in own_features:
            if feature["status"] == "closed":
                latest = terrain_features.latest_inspection(conn, int(str(feature["id"])))
                if latest is not None and latest["result"] == "fail":
                    issues.append(f"feature {feature['code']} closed after failed inspection")
            if feature["inspection_overdue"]:
                issues.append(
                    f"feature {feature['code']} inspection overdue by {feature['overdue_days']}d"
                )
        if zone["status"] == "open" and boundary_blocked:
            failures += 1
        zones_out.append(
            {
                "zone_code": code,
                "zone_kind": zone["kind"],
                "zone_status": zone["status"],
                "segments_ok": sum(1 for s in own_segments if s["status"] == "ok"),
                "segments_total": len(own_segments),
                "features_open": sum(1 for f in own_features if f["status"] == "open"),
                "features_total": len(own_features),
                "blocking_issues": issues,
            }
        )
    return {"as_of": stamp, "zones": zones_out, "readiness_failures": failures}
