"""Schedule plan reports: fairness, coverage, and gaps.

Split from schedule_lifecycle, which keeps approving,
discarding, and explaining plans. Fairness spreads filled
minutes across members, coverage states filled against
required per requirement, and gaps name what is still
unfilled; all three read stored plan rows only.
"""

from __future__ import annotations

from ridgeward import records, schedule_plan, timeutil, vocab
from ridgeward.schedule_lifecycle import _parse_explanation


def fairness_report(conn: records.Connection, code: str) -> dict[str, object]:
    plan = schedule_plan.get_plan(conn, code)
    rows = conn.execute(
        "SELECT m.code AS member_code, a.role, a.starts_at, a.ends_at "
        "FROM plan_assignments a JOIN members m ON m.id = a.member_id "
        "WHERE a.plan_id = ? AND a.status = 'filled' ORDER BY m.code, a.starts_at",
        (plan["id"],),
    ).fetchall()
    by_member: dict[str, dict[str, object]] = {}
    for row in rows:
        starts = timeutil.parse_stored_datetime(str(row["starts_at"]))
        ends = timeutil.parse_stored_datetime(str(row["ends_at"]))
        minutes = int((ends - starts).total_seconds()) // 60
        entry = by_member.setdefault(
            str(row["member_code"]),
            {"member_code": row["member_code"], "seats": 0, "minutes": 0, "roles": {}},
        )
        entry["seats"] = int(str(entry["seats"])) + 1
        entry["minutes"] = int(str(entry["minutes"])) + minutes
        roles = entry["roles"]
        if isinstance(roles, dict):
            roles[str(row["role"])] = int(str(roles.get(str(row["role"]), 0))) + 1
    members = [by_member[member_code] for member_code in sorted(by_member)]
    for entry in members:
        entry["hours"] = round(int(str(entry["minutes"])) / 60, 2)
    totals = [int(str(entry["minutes"])) for entry in members]
    spread = max(totals) - min(totals) if totals else 0
    return {
        "plan_code": plan["code"],
        "members_assigned": len(members),
        "total_minutes": sum(totals),
        "mean_minutes": round(sum(totals) / len(totals), 1) if totals else 0,
        "min_minutes": min(totals) if totals else 0,
        "max_minutes": max(totals) if totals else 0,
        "spread_minutes": spread,
        "spread_hours": round(spread / 60, 2),
        "members": members,
    }


def coverage_report(conn: records.Connection, code: str) -> list[dict[str, object]]:
    plan = schedule_plan.get_plan(conn, code)
    rows = conn.execute(
        "SELECT z.code AS zone_code, a.role, COUNT(*) AS required, "
        "SUM(a.status = 'filled') AS filled, SUM(a.status = 'unfilled') AS unfilled "
        "FROM plan_assignments a JOIN zones z ON z.id = a.zone_id "
        "WHERE a.plan_id = ? GROUP BY z.code, a.role ORDER BY z.code, a.role",
        (plan["id"],),
    ).fetchall()
    report: list[dict[str, object]] = []
    for row in rows:
        required = int(row["required"])
        filled = int(row["filled"])
        report.append(
            {
                "zone_code": row["zone_code"],
                "role": row["role"],
                "required": required,
                "filled": filled,
                "unfilled": int(row["unfilled"]),
                "fill_pct": round(100 * filled / required, 1) if required else 100.0,
            }
        )
    return report


def gaps_report(conn: records.Connection, code: str) -> list[dict[str, object]]:
    plan = schedule_plan.get_plan(conn, code)
    rows = conn.execute(
        "SELECT a.on_date, a.seat, a.role, a.priority, a.starts_at, a.ends_at, "
        "a.explanation, r.code AS requirement_code, z.code AS zone_code "
        "FROM plan_assignments a "
        "JOIN coverage_requirements r ON r.id = a.requirement_id "
        "JOIN zones z ON z.id = a.zone_id "
        "WHERE a.plan_id = ? AND a.status = 'unfilled'",
        (plan["id"],),
    ).fetchall()
    gaps: list[dict[str, object]] = []
    for row in rows:
        gaps.append(
            {
                "requirement_code": row["requirement_code"],
                "zone_code": row["zone_code"],
                "role": row["role"],
                "priority": row["priority"],
                "on_date": row["on_date"],
                "seat": int(row["seat"]),
                "starts_at": row["starts_at"],
                "ends_at": row["ends_at"],
                "rejection_counts": _parse_explanation(str(row["explanation"]))["counts"],
            }
        )
    gaps.sort(
        key=lambda gap: (
            vocab.SCHEDULE_PRIORITY_RANK[str(gap["priority"])],
            str(gap["on_date"]),
            str(gap["zone_code"]),
            str(gap["requirement_code"]),
            int(str(gap["seat"])),
        )
    )
    return gaps
