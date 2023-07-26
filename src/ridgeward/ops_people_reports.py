"""People analytics: certifications, shifts, training, schedule risk.

Coverage is a people problem before it is a roster problem: who is
certified, who actually shows up, and where one person is the
whole bench. Exact counts and minutes throughout.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import ops_analytics_common as oc

_SHIFT_MINUTES = (
    "(CAST(strftime('%s', s.ends_at) AS INTEGER) "
    "- CAST(strftime('%s', s.starts_at) AS INTEGER)) / 60"
)


def cert_expiry_forecast(
    conn: sqlite3.Connection, *, as_of: str | None = None, within_days: int | None = None
) -> dict[str, object]:
    """Certification expiry forecast with sole-holder risk per kind.

    The latest expiry per member and kind is the live credential.
    A kind with exactly one valid holder whose credential expires
    inside the horizon (or already did) is a sole-holder risk: one
    sick day from losing the capability. ``attention`` counts
    expired credentials plus sole-holder risks.
    """
    day = oc.as_of_day(as_of)
    horizon = oc.bounded(within_days, "within_days", default=90, minimum=0, maximum=730)
    rows = conn.execute(
        "SELECT m.code AS member_code, c.kind, MAX(c.expires_on) AS expires_on "
        "FROM certifications c JOIN members m ON m.id = c.member_id "
        "WHERE m.status = 'active' GROUP BY m.id, c.kind ORDER BY c.kind, m.code"
    ).fetchall()
    kinds: dict[str, dict[str, object]] = {}
    expiring: list[dict[str, object]] = []
    expired = 0
    for row in rows:
        kind = str(row["kind"])
        expires = date.fromisoformat(str(row["expires_on"]))
        days = (expires - day).days
        entry = kinds.setdefault(
            kind,
            {
                "kind": kind,
                "holders": 0,
                "valid_holders": 0,
                "expiring": 0,
                "expired": 0,
                "sole_holder_risk": False,
            },
        )
        entry["holders"] = int(str(entry["holders"])) + 1
        if days < 0:
            entry["expired"] = int(str(entry["expired"])) + 1
            expired += 1
        else:
            entry["valid_holders"] = int(str(entry["valid_holders"])) + 1
        if days <= horizon:
            entry["expiring"] = int(str(entry["expiring"])) + 1
            expiring.append(
                {
                    "member_code": str(row["member_code"]),
                    "kind": kind,
                    "expires_on": expires.isoformat(),
                    "days_until_expiry": days,
                    "state": "expired" if days < 0 else "due_30" if days <= 30 else "due_horizon",
                }
            )
    sole_risks = 0
    for entry in kinds.values():
        risk = int(str(entry["valid_holders"])) <= 1 and int(str(entry["expiring"])) > 0
        entry["sole_holder_risk"] = risk
        sole_risks += 1 if risk else 0
    expiring.sort(key=lambda e: (int(str(e["days_until_expiry"])), str(e["member_code"])))
    return {
        "as_of": day.isoformat(),
        "within_days": horizon,
        "kinds": [kinds[name] for name in sorted(kinds)],
        "expiring": expiring,
        "attention": expired + sole_risks,
    }


def shift_fill_rate(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Minimum staffing versus assigned members, by zone.

    Fill is assigned seats (assigned, confirmed, or completed)
    over summed minimum staff on live shifts; declined and no-show
    assignments do not fill a seat. ``attention`` counts shifts
    that start below their minimum.
    """
    start, end = oc.window(from_on, to_on)
    bounds = (oc.stamp(start), oc.stamp(start), oc.stamp(end), oc.stamp(end))
    rows = conn.execute(
        "SELECT z.code AS zone_code, s.id, s.min_staff, "
        "(SELECT COUNT(*) FROM assignments a WHERE a.shift_id = s.id "
        "AND a.status IN ('assigned', 'confirmed', 'completed')) AS assigned "
        "FROM shifts s JOIN zones z ON z.id = s.zone_id "
        "WHERE s.status != 'cancelled' "
        "AND (? IS NULL OR date(s.starts_at) >= ?) "
        "AND (? IS NULL OR date(s.starts_at) <= ?) ORDER BY z.code, s.starts_at",
        bounds,
    ).fetchall()
    zones: dict[str, dict[str, object]] = {}
    attention = 0
    for row in rows:
        entry = zones.setdefault(
            str(row["zone_code"]),
            {
                "zone_code": str(row["zone_code"]),
                "shifts": 0,
                "min_staff": 0,
                "assigned": 0,
                "understaffed_shifts": 0,
                "fill_rate_pct_x100": None,
            },
        )
        entry["shifts"] = int(str(entry["shifts"])) + 1
        entry["min_staff"] = int(str(entry["min_staff"])) + int(row["min_staff"])
        entry["assigned"] = int(str(entry["assigned"])) + int(row["assigned"])
        if int(row["assigned"]) < int(row["min_staff"]):
            entry["understaffed_shifts"] = int(str(entry["understaffed_shifts"])) + 1
            attention += 1
    for entry in zones.values():
        entry["fill_rate_pct_x100"] = oc.pct_x100(
            int(str(entry["assigned"])), int(str(entry["min_staff"]))
        )
    return {
        "from_on": oc.stamp(start),
        "to_on": oc.stamp(end),
        "zones": [zones[name] for name in sorted(zones)],
        "attention": attention,
    }


def member_hours_equity(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Assigned shift minutes per active member, and how lopsided they are.

    Confirmed and completed assignments count. Every active member
    is listed, including zeros, so the bench is visible; the
    max-to-min ratio covers members who worked at all.
    ``attention`` fires when one member carries over forty percent
    of all minutes or the ratio reaches three to one.
    """
    start, end = oc.window(from_on, to_on)
    bounds = (oc.stamp(start), oc.stamp(start), oc.stamp(end), oc.stamp(end))
    rows = conn.execute(
        "SELECT m.code AS member_code, m.role, "
        f"(SELECT COALESCE(SUM({_SHIFT_MINUTES}), 0) FROM assignments a "
        "JOIN shifts s ON s.id = a.shift_id WHERE a.member_id = m.id "
        "AND a.status IN ('confirmed', 'completed') AND s.status != 'cancelled' "
        "AND (? IS NULL OR date(s.starts_at) >= ?) "
        "AND (? IS NULL OR date(s.starts_at) <= ?)) AS minutes, "
        "(SELECT COUNT(*) FROM assignments a JOIN shifts s ON s.id = a.shift_id "
        "WHERE a.member_id = m.id AND a.status IN ('confirmed', 'completed') "
        "AND s.status != 'cancelled' "
        "AND (? IS NULL OR date(s.starts_at) >= ?) "
        "AND (? IS NULL OR date(s.starts_at) <= ?)) AS shifts "
        "FROM members m WHERE m.status = 'active' ORDER BY m.code",
        bounds + bounds,
    ).fetchall()
    total = sum(int(row["minutes"]) for row in rows)
    members: list[dict[str, object]] = []
    for row in rows:
        minutes = int(row["minutes"])
        members.append(
            {
                "member_code": str(row["member_code"]),
                "role": str(row["role"]),
                "shifts": int(row["shifts"]),
                "minutes": minutes,
                "share_pct_x100": oc.pct_x100(minutes, total),
            }
        )
    worked = [int(str(m["minutes"])) for m in members if int(str(m["minutes"])) > 0]
    ratio = oc.scaled_x100(max(worked), min(worked)) if worked else None
    top_share = max(
        (int(str(m["share_pct_x100"])) for m in members if m["share_pct_x100"] is not None),
        default=None,
    )
    attention = (
        1
        if (top_share is not None and top_share > 4000) or (ratio is not None and ratio >= 300)
        else 0
    )
    return {
        "from_on": oc.stamp(start),
        "to_on": oc.stamp(end),
        "total_minutes": total,
        "members": members,
        "max_min_ratio_x100": ratio,
        "attention": attention,
    }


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
    bounds = (oc.stamp(start), oc.stamp(start), oc.stamp(end), oc.stamp(end))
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
    return {
        "from_on": oc.stamp(start),
        "to_on": oc.stamp(end),
        "kinds": kinds,
        "attention": attention,
    }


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
    return {
        "as_of": day.isoformat(),
        "plans": [plans[name] for name in sorted(plans)],
        "roles": [roles[name] for name in sorted(roles)],
        "attention": attention,
    }
