"""People reports: training throughput and schedule plan risk.

Throughput counts training delivered against plan; plan risk
flags shifts the roster cannot cover as stated. Certification,
fill-rate, and hours-equity reports stay in ops_people_reports."""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import ops_analytics_common as oc


def training_throughput(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Course sessions, seat use, attendance, and scores by cert kind.

    Attendance rate is attended over attended-plus-absent (excused
    and merely registered do not punish a course); seat use is
    enrolled over capacity. ``attention`` counts kinds whose
    attendance rate falls under seventy percent.
    """
    start, end = oc.window(from_on, to_on)
    bounds = oc.bounds(start, end)
    rows = conn.execute(
        "SELECT c.certification_kind AS kind, COUNT(DISTINCT s.id) AS sessions, "
        "(SELECT COALESCE(SUM(s2.capacity), 0) FROM course_sessions s2 "
        "JOIN courses c2 ON c2.id = s2.course_id "
        "WHERE c2.certification_kind = c.certification_kind "
        "AND (? IS NULL OR date(s2.starts_at) >= ?) "
        "AND (? IS NULL OR date(s2.starts_at) <= ?)) AS capacity, "
        "SUM(a.status IN ('registered', 'attended')) AS enrolled, "
        "SUM(a.status = 'attended') AS attended, "
        "SUM(a.status = 'absent') AS absent, "
        "SUM(a.status = 'excused') AS excused, "
        "COALESCE(SUM(a.score_percent), 0) AS score_total, "
        "SUM(a.score_percent IS NOT NULL) AS scored "
        "FROM courses c JOIN course_sessions s ON s.course_id = c.id "
        "LEFT JOIN attendance a ON a.session_id = s.id "
        "WHERE (? IS NULL OR date(s.starts_at) >= ?) "
        "AND (? IS NULL OR date(s.starts_at) <= ?) "
        "GROUP BY c.certification_kind ORDER BY c.certification_kind",
        bounds + bounds,
    ).fetchall()
    kinds: list[dict[str, object]] = []
    attention = 0
    for row in rows:
        attended, absent = int(row["attended"] or 0), int(row["absent"] or 0)
        rate = oc.pct_x100(attended, attended + absent)
        flagged = rate is not None and rate < 7000
        attention += 1 if flagged else 0
        kinds.append(
            {
                "certification_kind": str(row["kind"]),
                "sessions": int(row["sessions"]),
                "capacity": int(row["capacity"]),
                "enrolled": int(row["enrolled"] or 0),
                "attended": attended,
                "absent": absent,
                "excused": int(row["excused"] or 0),
                "attendance_rate_pct_x100": rate,
                "seat_use_pct_x100": oc.pct_x100(int(row["enrolled"] or 0), int(row["capacity"])),
                "avg_score_x100": oc.scaled_x100(int(row["score_total"]), int(row["scored"] or 0)),
                "needs_attention": flagged,
            }
        )
    return oc.windowed(start, end, attention, kinds=kinds)


def schedule_plan_risk(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    """Unfilled plan seats by role, and which plans carry the risk.

    Draft gaps are planning; gaps in an approved plan, or in a plan
    starting within seven days, are coverage risk. Force-approved
    plans are named because their gaps were accepted knowingly.
    ``attention`` counts unfilled seats in risky plans.
    """
    day = oc.as_of_day(as_of)
    rows = conn.execute(
        "SELECT p.code AS plan_code, p.status, p.starts_on, p.force_approved, "
        "pa.role, pa.status AS slot_status, COUNT(*) AS slots "
        "FROM schedule_plans p LEFT JOIN plan_assignments pa ON pa.plan_id = p.id "
        "WHERE p.status IN ('draft', 'approved') "
        "GROUP BY p.id, pa.role, pa.status ORDER BY p.code, pa.role"
    ).fetchall()
    plans: dict[str, dict[str, object]] = {}
    roles: dict[str, dict[str, object]] = {}
    attention = 0
    for row in rows:
        starts = date.fromisoformat(str(row["starts_on"]))
        risky = row["status"] == "approved" or (starts - day).days <= 7
        plan = plans.setdefault(
            str(row["plan_code"]),
            {
                "plan_code": str(row["plan_code"]),
                "status": str(row["status"]),
                "starts_on": str(row["starts_on"]),
                "force_approved": bool(row["force_approved"]),
                "filled": 0,
                "unfilled": 0,
                "risky": risky,
            },
        )
        if row["role"] is None:
            continue
        role = roles.setdefault(
            str(row["role"]),
            {"role": str(row["role"]), "filled": 0, "unfilled": 0, "unfilled_rate_pct_x100": None},
        )
        key = "filled" if row["slot_status"] == "filled" else "unfilled"
        plan[key] = int(str(plan[key])) + int(row["slots"])
        role[key] = int(str(role[key])) + int(row["slots"])
        if key == "unfilled" and risky:
            attention += int(row["slots"])
    for role in roles.values():
        role["unfilled_rate_pct_x100"] = oc.pct_x100(
            int(str(role["unfilled"])),
            int(str(role["filled"])) + int(str(role["unfilled"])),
        )
    return oc.dated(
        day,
        attention,
        plans=[plans[name] for name in sorted(plans)],
        roles=[roles[name] for name in sorted(roles)],
    )
