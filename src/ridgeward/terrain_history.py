"""Terrain workload and closure history.

terrain_reports answers the morning readiness question; this
module looks back: how much inspection work each zone carries
and how its closures have run over a window."""

from __future__ import annotations

import sqlite3

from ridgeward import terrain_common, timeutil, validation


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
