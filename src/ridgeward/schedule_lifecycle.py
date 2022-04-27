"""Plan lifecycle and reporting: approve, discard, explain, fairness.

Approval materializes a draft into real shifts through the existing
shift functions, so certification, roster-block, and overlap rules are
re-checked at approval time and any failure rolls the whole approval
back, leaving the plan a draft. Reports read only stored plan rows.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date

from ridgeward import records, schedule_plan, scheduling, shifts, timeutil, vocab
from ridgeward.errors import ConflictError, NotFoundError
from ridgeward.store import Store


def _require_draft(plan: dict[str, object], target: str) -> None:
    records.require_transition(
        vocab.PLAN_TRANSITIONS, str(plan["status"]), target, "schedule plan", str(plan["code"])
    )


def discard_plan(store: Store, actor: str, code: str) -> dict[str, object]:
    with store.write_transaction():
        plan = schedule_plan.get_plan(store.conn, code)
        _require_draft(plan, "discarded")
        store.conn.execute(
            "UPDATE schedule_plans SET status = 'discarded', updated_at = ? WHERE id = ?",
            (timeutil.now_stamp(), plan["id"]),
        )
        store.audit(
            actor, "discard", "schedule_plan", records.record_id(plan), {"code": plan["code"]}
        )
    return schedule_plan.show_plan(store.conn, code)


def _shift_code_for(
    conn: sqlite3.Connection, plan: dict[str, object], group: dict[str, object]
) -> str:
    on_date = timeutil.parse_stored_date(str(group["on_date"]))
    readable = f"{plan['code']}-{group['requirement_code']}-{on_date:%m%d}"
    fallback = f"PL{plan['id']}R{group['requirement_id']}D{on_date:%y%m%d}"
    base = readable if len(readable) <= 32 else fallback
    candidate = base
    suffix = 2
    while conn.execute("SELECT id FROM shifts WHERE code = ?", (candidate,)).fetchone():
        tail = f"-{suffix}"
        candidate = base[: 32 - len(tail)] + tail
        suffix += 1
    return candidate


def approve_plan(store: Store, actor: str, code: str, *, force: bool = False) -> dict[str, object]:
    stamp = timeutil.now_stamp()
    created_shifts: list[str] = []
    with store.write_transaction():
        plan = schedule_plan.get_plan(store.conn, code)
        _require_draft(plan, "approved")
        blocking = int(str(plan["blocking_unfilled"]))
        if blocking and not force:
            raise ConflictError(
                f"plan {plan['code']} has {blocking} unfilled high/critical seat(s); "
                "fill them or approve with --force",
                code="plan_has_blocking_gaps",
            )
        groups = store.conn.execute(
            "SELECT a.requirement_id, a.on_date, a.starts_at, a.ends_at, a.role, "
            "r.code AS requirement_code, z.code AS zone_code, COUNT(*) AS seats "
            "FROM plan_assignments a "
            "JOIN coverage_requirements r ON r.id = a.requirement_id "
            "JOIN zones z ON z.id = a.zone_id "
            "WHERE a.plan_id = ? AND EXISTS (SELECT 1 FROM plan_assignments f "
            "WHERE f.plan_id = a.plan_id AND f.requirement_id = a.requirement_id "
            "AND f.on_date = a.on_date AND f.status = 'filled') "
            "GROUP BY a.requirement_id, a.on_date ORDER BY a.on_date, r.code",
            (plan["id"],),
        ).fetchall()
        for group in groups:
            shift_code = _shift_code_for(store.conn, plan, dict(group))
            shifts.create_shift(
                store,
                actor,
                code=shift_code,
                zone_code=str(group["zone_code"]),
                starts_at=str(group["starts_at"]),
                ends_at=str(group["ends_at"]),
                min_staff=int(group["seats"]),
                notes=f"Schedule plan {plan['code']} requirement {group['requirement_code']}",
            )
            created_shifts.append(shift_code)
            filled = store.conn.execute(
                "SELECT a.id, a.role, m.code AS member_code FROM plan_assignments a "
                "JOIN members m ON m.id = a.member_id "
                "WHERE a.plan_id = ? AND a.requirement_id = ? AND a.on_date = ? "
                "AND a.status = 'filled' ORDER BY a.seat",
                (plan["id"], group["requirement_id"], group["on_date"]),
            ).fetchall()
            for seat in filled:
                shifts.assign_member(
                    store,
                    actor,
                    shift_code=shift_code,
                    member_code=str(seat["member_code"]),
                    assignment_role=str(seat["role"]),
                )
                store.conn.execute(
                    "UPDATE plan_assignments SET shift_code = ? WHERE id = ?",
                    (shift_code, seat["id"]),
                )
        store.conn.execute(
            "UPDATE schedule_plans SET status = 'approved', force_approved = ?, "
            "approved_at = ?, updated_at = ? WHERE id = ?",
            (1 if force and blocking else 0, stamp, stamp, plan["id"]),
        )
        store.audit(
            actor,
            "approve",
            "schedule_plan",
            records.record_id(plan),
            {"code": plan["code"], "force": force, "shifts": created_shifts},
        )
    approved = schedule_plan.show_plan(store.conn, code)
    approved["shifts_created"] = created_shifts
    return approved


def _parse_explanation(raw: str) -> dict[str, object]:
    parsed: object = json.loads(raw)
    if not isinstance(parsed, dict):
        return {"counts": {}, "candidates": []}
    counts = parsed.get("counts")
    candidates = parsed.get("candidates")
    return {
        "counts": counts if isinstance(counts, dict) else {},
        "candidates": candidates if isinstance(candidates, list) else [],
    }


def explain_slot(
    conn: sqlite3.Connection, code: str, *, requirement_code: str, on_date: str
) -> dict[str, object]:
    plan = schedule_plan.get_plan(conn, code)
    requirement = scheduling.show_requirement(conn, requirement_code)
    explained_on: date = timeutil.parse_date(on_date, "date")
    rows = conn.execute(
        "SELECT a.seat, a.status, a.explanation, m.code AS member_code "
        "FROM plan_assignments a LEFT JOIN members m ON m.id = a.member_id "
        "WHERE a.plan_id = ? AND a.requirement_id = ? AND a.on_date = ? ORDER BY a.seat",
        (plan["id"], requirement["id"], timeutil.format_date(explained_on)),
    ).fetchall()
    if not rows:
        raise NotFoundError(
            f"plan {plan['code']} has no seat for requirement {requirement['code']} "
            f"on {timeutil.format_date(explained_on)}",
            code="plan_slot_not_found",
        )
    seats: list[dict[str, object]] = []
    for row in rows:
        explanation = _parse_explanation(str(row["explanation"]))
        seats.append(
            {
                "seat": int(row["seat"]),
                "status": row["status"],
                "member_code": row["member_code"],
                "rejection_counts": explanation["counts"],
                "candidates": explanation["candidates"],
            }
        )
    return {
        "plan_code": plan["code"],
        "requirement_code": requirement["code"],
        "on_date": timeutil.format_date(explained_on),
        "seats": seats,
    }


def fairness_report(conn: sqlite3.Connection, code: str) -> dict[str, object]:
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


def coverage_report(conn: sqlite3.Connection, code: str) -> list[dict[str, object]]:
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


def gaps_report(conn: sqlite3.Connection, code: str) -> list[dict[str, object]]:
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
