"""Per-zone terrain readiness, split from terrain_reports.

Readiness answers the morning question per zone: how much of the
boundary is verified ok, how much of the park is open, and what
is blocking. Only segment state blocks an open zone; repair and
feature issues are listed without blocking the verdict."""

from __future__ import annotations

import sqlite3

from ridgeward import (
    terrain_boundary,
    terrain_common,
    terrain_features,
    terrain_repairs,
    timeutil,
)


def _pct(part: int, whole: int) -> float | None:
    """A one-decimal percentage, or None when there is nothing to rate."""
    return round(100.0 * part / whole, 1) if whole else None


def _segment_issues(
    own_segments: list[dict[str, object]],
) -> tuple[list[str], bool]:
    """Segment issues; either kind also blocks the zone boundary."""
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
    return issues, boundary_blocked


def _repair_issues(code: str, repairs: list[dict[str, object]]) -> list[str]:
    """Critical or overdue open repairs in one zone."""
    issues: list[str] = []
    for repair in repairs:
        if repair["zone_code"] != code or repair["status"] not in ("open", "in_progress"):
            continue
        if repair["priority"] == "critical":
            issues.append(f"repair {repair['code']} critical open")
        if repair["overdue"]:
            issues.append(f"repair {repair['code']} overdue by {repair['overdue_days']}d")
    return issues


def _feature_issues(
    conn: sqlite3.Connection, own_features: list[dict[str, object]]
) -> list[str]:
    """Closed-after-failure and overdue-inspection feature issues."""
    issues: list[str] = []
    for feature in own_features:
        if feature["status"] == "closed":
            latest = terrain_features.latest_inspection(conn, int(str(feature["id"])))
            if latest is not None and latest["result"] == "fail":
                issues.append(f"feature {feature['code']} closed after failed inspection")
        if feature["inspection_overdue"]:
            issues.append(
                f"feature {feature['code']} inspection overdue by {feature['overdue_days']}d"
            )
    return issues


def _zone_issues(
    conn: sqlite3.Connection,
    code: str,
    own_segments: list[dict[str, object]],
    own_features: list[dict[str, object]],
    repairs: list[dict[str, object]],
) -> tuple[list[str], bool]:
    """Blocking issues for one zone, and whether its boundary is blocked.

    Only segment state blocks the boundary verdict; repair and
    feature issues are listed without blocking it.
    """
    issues, boundary_blocked = _segment_issues(own_segments)
    issues.extend(_repair_issues(code, repairs))
    issues.extend(_feature_issues(conn, own_features))
    return issues, boundary_blocked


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
        issues, boundary_blocked = _zone_issues(
            conn, code, own_segments, own_features, repairs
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
                "segments_ok_pct": _pct(
                    sum(1 for s in own_segments if s["status"] == "ok"),
                    len(own_segments),
                ),
                "boundary_length_m": sum(
                    int(str(s["length_m"])) for s in own_segments if s["status"] != "closed"
                ),
                "features_open": sum(1 for f in own_features if f["status"] == "open"),
                "features_total": len(own_features),
                "features_open_pct": _pct(
                    sum(1 for f in own_features if f["status"] == "open"),
                    len(own_features),
                ),
                "blocking_issues": issues,
            }
        )
    return {"as_of": stamp, "zones": zones_out, "readiness_failures": failures}
