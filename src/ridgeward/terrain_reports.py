"""Terrain summary and per-zone readiness.

Readiness answers the morning question per zone: how much of the
boundary is verified ok, how much of the park is open, and what is
blocking. Its exit code goes negative when any open zone has a
needs_repair boundary segment or an overdue boundary check.
"""

from __future__ import annotations

import sqlite3

from ridgeward import (
    terrain_boundary,
    terrain_common,
    terrain_features,
    terrain_repairs,
    timeutil,
    validation,
)


def _pct(part: int, whole: int) -> float | None:
    """A one-decimal percentage, or None when there is nothing to rate."""
    return round(100.0 * part / whole, 1) if whole else None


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
        "segments_ok_length_m": int(
            conn.execute(
                "SELECT COALESCE(SUM(length_m), 0) FROM boundary_segments WHERE status = 'ok'"
            ).fetchone()[0]
        ),
        "features_open": int(
            conn.execute("SELECT COUNT(*) FROM terrain_features WHERE status = 'open'").fetchone()[
                0
            ]
        ),
        "unassigned_open_repairs": int(
            conn.execute(
                "SELECT COUNT(*) FROM boundary_repairs "
                "WHERE status IN ('open', 'in_progress') "
                "AND assigned_member_id IS NULL"
            ).fetchone()[0]
        ),
        "checks_last_7d": int(
            conn.execute(
                "SELECT COUNT(*) FROM boundary_checks "
                "WHERE date(checked_at) > date(?, '-7 days') "
                "AND date(checked_at) <= ?",
                (stamp, stamp),
            ).fetchone()[0]
        ),
        "inspections_last_7d": int(
            conn.execute(
                "SELECT COUNT(*) FROM feature_inspections "
                "WHERE date(inspected_at) > date(?, '-7 days') "
                "AND date(inspected_at) <= ?",
                (stamp, stamp),
            ).fetchone()[0]
        ),
        "boundary_length_by_kind_m": {
            str(row[0]): int(row[1])
            for row in conn.execute(
                "SELECT kind, SUM(length_m) FROM boundary_segments "
                "WHERE status != 'closed' GROUP BY kind"
            ).fetchall()
        },
        "zones_without_segments": [
            str(row[0])
            for row in conn.execute(
                "SELECT z.code FROM zones z WHERE NOT EXISTS "
                "(SELECT 1 FROM boundary_segments s WHERE s.zone_id = z.id) "
                "ORDER BY z.code"
            ).fetchall()
        ],
        "park_zones_without_features": [
            str(row[0])
            for row in conn.execute(
                "SELECT z.code FROM zones z WHERE z.kind = 'terrain_park' "
                "AND NOT EXISTS "
                "(SELECT 1 FROM terrain_features f WHERE f.zone_id = z.id) "
                "ORDER BY z.code"
            ).fetchall()
        ],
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


def sweep(conn: sqlite3.Connection, *, as_of: str | None = None) -> list[dict[str, object]]:
    """The morning work list: everything overdue, worst first.

    Open critical repairs lead, then overdue boundary checks, overdue
    feature inspections, and other overdue repairs; inside each band
    the longest-overdue item comes first. An empty sweep is the only
    quiet morning, so the handler answers negative when it is not.
    """
    when = terrain_common.as_of_date(as_of)
    stamp = timeutil.format_date(when)
    items: list[dict[str, object]] = []
    for repair in terrain_repairs.list_repairs(conn, as_of=stamp):
        if repair["status"] not in ("open", "in_progress"):
            continue
        if repair["priority"] == "critical":
            band = 0
        elif repair["overdue"]:
            band = 3
        else:
            continue
        items.append(
            {
                "band": band,
                "kind": "repair",
                "code": repair["code"],
                "zone_code": repair["zone_code"],
                "detail": f"{repair['priority']} repair on {repair['segment_code']}",
                "overdue_days": repair["overdue_days"],
                "due_on": repair["due_on"],
            }
        )
    for segment in terrain_boundary.overdue_checks(conn, as_of=stamp):
        items.append(
            {
                "band": 1,
                "kind": "boundary_check",
                "code": segment["code"],
                "zone_code": segment["zone_code"],
                "detail": f"{segment['kind']} segment {segment['status']}",
                "overdue_days": segment["overdue_days"],
                "due_on": segment["next_due_on"],
            }
        )
    for feature in terrain_features.inspections_due(conn, as_of=stamp):
        items.append(
            {
                "band": 2,
                "kind": "feature_inspection",
                "code": feature["code"],
                "zone_code": feature["zone_code"],
                "detail": f"{feature['kind']} feature {feature['status']}",
                "overdue_days": feature["overdue_days"],
                "due_on": feature["next_inspection_due_on"],
            }
        )
    items.sort(
        key=lambda item: (
            int(str(item["band"])),
            -int(str(item["overdue_days"])),
            str(item["code"]),
        )
    )
    for item in items:
        del item["band"]
    return items


def workload(
    conn: sqlite3.Connection, *, as_of: str | None = None, days: int = 30
) -> list[dict[str, object]]:
    """Who has been carrying terrain work lately, busiest first.

    Counts boundary checks and feature inspections inside the trailing
    window plus currently open assigned repairs, for every active
    member including those at zero, so a lead can see both the load
    and the spare hands before assigning the next repair.
    """
    when = terrain_common.as_of_date(as_of)
    stamp = timeutil.format_date(when)
    window = validation.require_int(days, "days", minimum=1, maximum=365)
    rows = conn.execute(
        "SELECT m.code AS member_code, m.name AS member_name, "
        "(SELECT COUNT(*) FROM boundary_checks c WHERE c.member_id = m.id "
        "AND date(c.checked_at) > date(?, '-' || ? || ' days') "
        "AND date(c.checked_at) <= ?) AS checks, "
        "(SELECT COUNT(*) FROM feature_inspections i WHERE i.member_id = m.id "
        "AND date(i.inspected_at) > date(?, '-' || ? || ' days') "
        "AND date(i.inspected_at) <= ?) AS inspections, "
        "(SELECT COUNT(*) FROM boundary_repairs r "
        "WHERE r.assigned_member_id = m.id "
        "AND r.status IN ('open', 'in_progress')) AS open_repairs "
        "FROM members m WHERE m.status = 'active' ORDER BY m.code",
        (stamp, window, stamp, stamp, window, stamp),
    ).fetchall()
    people = [
        {
            "member_code": row["member_code"],
            "member_name": row["member_name"],
            "checks": int(row["checks"]),
            "inspections": int(row["inspections"]),
            "open_repairs": int(row["open_repairs"]),
            "total": int(row["checks"]) + int(row["inspections"]) + int(row["open_repairs"]),
        }
        for row in rows
    ]
    people.sort(key=lambda person: (-int(str(person["total"])), str(person["member_code"])))
    return people


def closure_history(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    """Feature maintenance-closure history in exact inclusive days.

    A closure from Jan 3 to Jan 5 shut the feature for 3 days.
    Cancelled closures count as decisions, not shut days, so they
    add to the count but not the days. An active closure whose
    window ended before ``as_of`` is overdue to complete (or sync);
    the report answers negative while any exist. The next
    scheduled closure per feature is named so shaping work can be
    planned around it.
    """
    when = terrain_common.as_of_date(as_of)
    rows = conn.execute(
        "SELECT c.code, c.starts_on, c.ends_on, c.reason, c.status, "
        "f.code AS feature_code, f.kind AS feature_kind, f.status AS feature_status "
        "FROM feature_closures c JOIN terrain_features f ON f.id = c.feature_id "
        "ORDER BY f.code, c.starts_on, c.code"
    ).fetchall()
    features: dict[str, dict[str, object]] = {}
    overdue: list[dict[str, object]] = []
    for row in rows:
        starts = timeutil.parse_stored_date(str(row["starts_on"]))
        ends = timeutil.parse_stored_date(str(row["ends_on"]))
        days = (ends - starts).days + 1
        entry = features.setdefault(
            str(row["feature_code"]),
            {
                "feature_code": row["feature_code"],
                "feature_kind": row["feature_kind"],
                "feature_status": row["feature_status"],
                "closures": 0,
                "scheduled": 0,
                "active": 0,
                "completed": 0,
                "cancelled": 0,
                "closure_days": 0,
                "longest_closure_days": 0,
                "next_scheduled": None,
            },
        )
        entry["closures"] = int(str(entry["closures"])) + 1
        entry[str(row["status"])] = int(str(entry[str(row["status"])])) + 1
        if row["status"] != "cancelled":
            entry["closure_days"] = int(str(entry["closure_days"])) + days
            entry["longest_closure_days"] = max(int(str(entry["longest_closure_days"])), days)
        if row["status"] == "scheduled" and entry["next_scheduled"] is None:
            entry["next_scheduled"] = {
                "closure_code": row["code"],
                "starts_on": row["starts_on"],
                "ends_on": row["ends_on"],
                "reason": row["reason"],
            }
        if row["status"] == "active" and ends < when:
            overdue.append(
                {
                    "closure_code": row["code"],
                    "feature_code": row["feature_code"],
                    "ends_on": row["ends_on"],
                    "overdue_days": (when - ends).days,
                }
            )
    feature_rows = sorted(
        features.values(),
        key=lambda item: (-int(str(item["closure_days"])), str(item["feature_code"])),
    )
    return {
        "as_of": timeutil.format_date(when),
        "closures": len(rows),
        "total_closure_days": sum(int(str(f["closure_days"])) for f in feature_rows),
        "features": feature_rows,
        "overdue_count": len(overdue),
        "overdue": overdue,
    }
