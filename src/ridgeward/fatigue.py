"""Fatigue flags, rest compliance, readiness, and the wellness summary.

Duty is measured, not claimed: rostered shift assignments (assigned,
confirmed, or completed on a non-cancelled shift) plus field exposure
logs, merged so overlapping shift and exposure time counts once. All
arithmetic is exact minutes against the member's effective rest rule
(role row, else global, else the seeded defaults). Reports carry the
exact numbers behind every reason so a lead can defend the call.
"""

from __future__ import annotations

import itertools
import sqlite3
from datetime import date, datetime, timedelta

from ridgeward import (
    exposure,
    members,
    records,
    rest_rules,
    standdowns,
    timeutil,
    validation,
    wellness,
)
from ridgeward import vocab_wellness as vw
from ridgeward.errors import ValidationError

Period = tuple[datetime, datetime]


def _day(value: str | None) -> date:
    return timeutil.parse_date(value, "on_date") if value else timeutil.today_utc()


def _active_members(conn: sqlite3.Connection) -> list[dict[str, object]]:
    rows = conn.execute("SELECT * FROM members WHERE status = 'active' ORDER BY code").fetchall()
    return [records.row_dict(row, ("id", "code", "name", "role", "status")) for row in rows]


def duty_periods(
    conn: sqlite3.Connection, member_pk: int, *, since: datetime, until: datetime
) -> list[Period]:
    """Merged duty periods (shifts + exposure) intersecting a window."""
    shift_rows = conn.execute(
        "SELECT s.starts_at, s.ends_at FROM assignments a "
        "JOIN shifts s ON s.id = a.shift_id WHERE a.member_id = ? "
        "AND a.status IN ('assigned', 'confirmed', 'completed') "
        "AND s.status != 'cancelled' AND s.starts_at < ? AND s.ends_at > ?",
        (member_pk, timeutil.format_datetime(until), timeutil.format_datetime(since)),
    ).fetchall()
    exposure_rows = conn.execute(
        "SELECT started_at, ended_at FROM exposure_logs WHERE member_id = ? "
        "AND started_at < ? AND ended_at > ?",
        (member_pk, timeutil.format_datetime(until), timeutil.format_datetime(since)),
    ).fetchall()
    raw: list[Period] = [
        (
            timeutil.parse_stored_datetime(str(row["starts_at"])),
            timeutil.parse_stored_datetime(str(row["ends_at"])),
        )
        for row in [*shift_rows, *exposure_rows]
    ]
    merged: list[Period] = []
    for start, end in sorted(raw):
        start, end = max(start, since), min(end, until)
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _minutes(periods: list[Period]) -> int:
    return sum(int((end - start).total_seconds()) // 60 for start, end in periods)


def _trailing(conn: sqlite3.Connection, member_pk: int, on: date, days: int) -> list[Period]:
    until = wellness.day_start(on + timedelta(days=1))
    return duty_periods(conn, member_pk, since=until - timedelta(days=days), until=until)


def _duty_days(periods: list[Period]) -> list[date]:
    days: set[date] = set()
    for start, end in periods:
        day = start.date()
        last = (end - timedelta(minutes=1)).date() if end > start else day
        while day <= last:
            days.add(day)
            day += timedelta(days=1)
    return sorted(days)


def _longest_run(days: list[date]) -> int:
    longest = run = 0
    previous: date | None = None
    for day in days:
        run = run + 1 if previous is not None and day - previous == timedelta(days=1) else 1
        longest = max(longest, run)
        previous = day
    return longest


def _current_streak(days: list[date], on: date) -> int:
    present = set(days)
    streak = 0
    day = on
    while day in present:
        streak += 1
        day -= timedelta(days=1)
    return streak


def _shortest_gap(periods: list[Period]) -> int | None:
    gaps = [
        int((later[0] - earlier[1]).total_seconds()) // 60
        for earlier, later in itertools.pairwise(periods)
    ]
    return min(gaps) if gaps else None


def _rule_for(conn: sqlite3.Connection, role: str) -> dict[str, object]:
    scope = role if role in ("lead", "patroller", "medic", "dispatcher") else "global"
    return rest_rules.effective_rest_rule(conn, scope)


def member_compliance(
    conn: sqlite3.Connection, member: dict[str, object], on: date
) -> dict[str, object]:
    """One member's measured duty against their rest rule, exact minutes."""
    member_pk = records.record_id(member)
    rule = _rule_for(conn, str(member["role"]))
    periods_28 = _trailing(conn, member_pk, on, 28)
    minutes_7 = _minutes(_trailing(conn, member_pk, on, 7))
    minutes_28 = _minutes(periods_28)
    days = _duty_days(periods_28)
    consecutive = _longest_run(days)
    gap = _shortest_gap(periods_28)
    cap_7 = int(str(rule["max_hours_7d"])) * 60
    cap_28 = cap_7 * 4
    min_rest = int(str(rule["min_rest_hours"])) * 60
    max_consecutive = int(str(rule["max_consecutive_days"]))
    violations: list[dict[str, object]] = []
    if minutes_7 > cap_7:
        violations.append(
            {"rule": "max_hours_7d", "measured_minutes": minutes_7, "limit_minutes": cap_7}
        )
    if minutes_28 > cap_28:
        violations.append(
            {"rule": "max_hours_28d", "measured_minutes": minutes_28, "limit_minutes": cap_28}
        )
    if consecutive > max_consecutive:
        violations.append(
            {
                "rule": "max_consecutive_days",
                "measured_days": consecutive,
                "limit_days": max_consecutive,
            }
        )
    if gap is not None and gap < min_rest:
        violations.append({"rule": "min_rest", "measured_minutes": gap, "limit_minutes": min_rest})
    return {
        "member_code": member["code"],
        "role": member["role"],
        "on_date": on.isoformat(),
        "minutes_7d": minutes_7,
        "cap_7d_minutes": cap_7,
        "minutes_28d": minutes_28,
        "cap_28d_minutes": cap_28,
        "duty_days_28d": len(days),
        "consecutive_duty_days": consecutive,
        "current_streak_days": _current_streak(days, on),
        "max_consecutive_days": max_consecutive,
        "shortest_rest_gap_minutes": gap,
        "min_rest_minutes": min_rest,
        "rule_source": rule["source"],
        "compliant": not violations,
        "violations": violations,
    }


def compliance_report(
    conn: sqlite3.Connection,
    *,
    on_date: str | None = None,
    member_code: str | None = None,
    violations_only: bool = False,
) -> list[dict[str, object]]:
    on = _day(on_date)
    if member_code:
        member = members.get_member(conn, member_code)
        rows = [member_compliance(conn, member, on)]
    else:
        rows = [member_compliance(conn, member, on) for member in _active_members(conn)]
    if violations_only:
        rows = [row for row in rows if not row["compliant"]]
    return rows


def _checkin_reasons(checkin: dict[str, object], on: date) -> list[dict[str, object]]:
    reasons: list[dict[str, object]] = []
    age = (on - timeutil.parse_stored_date(str(checkin["on_date"]))).days
    if age > vw.CHECKIN_RECENT_DAYS:
        return reasons
    if int(str(checkin["fatigue"])) >= vw.FATIGUE_FLAG_LEVEL:
        reasons.append(
            {"reason": "fatigue_high", "fatigue": checkin["fatigue"], "on_date": checkin["on_date"]}
        )
    if int(str(checkin["sleep_minutes"])) < vw.SLEEP_FLAG_MINUTES:
        reasons.append(
            {
                "reason": "sleep_low",
                "sleep_minutes": checkin["sleep_minutes"],
                "on_date": checkin["on_date"],
            }
        )
    if checkin["illness"]:
        reasons.append({"reason": "illness", "on_date": checkin["on_date"]})
    return reasons


def fatigue_flags(
    conn: sqlite3.Connection,
    *,
    on_date: str | None = None,
    max_hours_7d: int | None = None,
) -> list[dict[str, object]]:
    """Members flagged by a recent check-in or trailing-7d duty hours."""
    on = _day(on_date)
    override = validation.optional_int(max_hours_7d, "max_hours_7d", minimum=1, maximum=168)
    flagged: list[dict[str, object]] = []
    for member in _active_members(conn):
        member_pk = records.record_id(member)
        reasons: list[dict[str, object]] = []
        checkin = wellness.latest_checkin(conn, member_pk, on_or_before=on)
        if checkin is not None:
            reasons.extend(_checkin_reasons(checkin, on))
        minutes_7 = _minutes(_trailing(conn, member_pk, on, 7))
        cap = (
            override
            if override is not None
            else int(str(_rule_for(conn, str(member["role"]))["max_hours_7d"]))
        ) * 60
        if minutes_7 > cap:
            reasons.append(
                {"reason": "hours_7d_exceeded", "minutes_7d": minutes_7, "cap_minutes": cap}
            )
        if reasons:
            flagged.append(
                {
                    "member_code": member["code"],
                    "member_name": member["name"],
                    "role": member["role"],
                    "on_date": on.isoformat(),
                    "minutes_7d": minutes_7,
                    "reasons": reasons,
                }
            )
    return flagged


def member_readiness(
    conn: sqlite3.Connection, member: dict[str, object], on: date
) -> dict[str, object]:
    """Green/amber/red with explicit reasons; red beats amber beats green."""
    member_pk = records.record_id(member)
    compliance = member_compliance(conn, member, on)
    checkin = wellness.latest_checkin(conn, member_pk, on_or_before=on)
    standdown = standdowns.active_standdown_on(conn, member_pk, on)
    red: list[dict[str, object]] = []
    amber: list[dict[str, object]] = []
    if standdown is not None:
        red.append(
            {
                "reason": "stand_down_active",
                "standdown_code": standdown["code"],
                "ends_on": standdown["ends_on"],
            }
        )
    if checkin is None:
        amber.append({"reason": "no_checkin"})
    else:
        age = (on - timeutil.parse_stored_date(str(checkin["on_date"]))).days
        if age > vw.CHECKIN_RECENT_DAYS:
            amber.append(
                {"reason": "checkin_stale", "on_date": checkin["on_date"], "age_days": age}
            )
        else:
            if checkin["illness"]:
                red.append({"reason": "illness", "on_date": checkin["on_date"]})
            if int(str(checkin["fatigue"])) >= vw.FATIGUE_RED_LEVEL:
                red.append({"reason": "fatigue_red", "fatigue": checkin["fatigue"]})
            elif int(str(checkin["fatigue"])) >= vw.FATIGUE_FLAG_LEVEL:
                amber.append({"reason": "fatigue_high", "fatigue": checkin["fatigue"]})
            if int(str(checkin["sleep_minutes"])) < vw.SLEEP_RED_MINUTES:
                red.append({"reason": "sleep_red", "sleep_minutes": checkin["sleep_minutes"]})
            elif int(str(checkin["sleep_minutes"])) < vw.SLEEP_FLAG_MINUTES:
                amber.append({"reason": "sleep_low", "sleep_minutes": checkin["sleep_minutes"]})
            if int(str(checkin["soreness"])) >= vw.SORENESS_FLAG_LEVEL:
                amber.append({"reason": "soreness_high", "soreness": checkin["soreness"]})
    minutes_7 = int(str(compliance["minutes_7d"]))
    cap_7 = int(str(compliance["cap_7d_minutes"]))
    if minutes_7 > cap_7:
        red.append({"reason": "hours_7d_exceeded", "minutes_7d": minutes_7, "cap_minutes": cap_7})
    elif cap_7 and minutes_7 * 1000 >= cap_7 * vw.HOURS_AMBER_PER_MILLE:
        amber.append({"reason": "hours_7d_near_cap", "minutes_7d": minutes_7, "cap_minutes": cap_7})
    violations = compliance["violations"]
    assert isinstance(violations, list)
    for violation in violations:
        if isinstance(violation, dict) and violation["rule"] in (
            "max_consecutive_days",
            "min_rest",
        ):
            amber.append({"reason": f"rest_{violation['rule']}", **violation})
    level = "red" if red else "amber" if amber else "green"
    return {
        "member_code": member["code"],
        "member_name": member["name"],
        "role": member["role"],
        "on_date": on.isoformat(),
        "readiness": level,
        "reasons": red + amber,
        "latest_checkin_on": checkin["on_date"] if checkin else None,
        "minutes_7d": minutes_7,
        "cap_7d_minutes": cap_7,
        "standdown_code": standdown["code"] if standdown else None,
    }


def readiness_report(conn: sqlite3.Connection, *, on_date: str | None = None) -> dict[str, object]:
    on = _day(on_date)
    rows = [member_readiness(conn, member, on) for member in _active_members(conn)]
    counts = {
        level: sum(1 for row in rows if row["readiness"] == level) for level in vw.READINESS_LEVELS
    }
    return {"on_date": on.isoformat(), "counts": counts, "members": rows}


def readiness_show(
    conn: sqlite3.Connection, member_code: str, *, on_date: str | None = None
) -> dict[str, object]:
    member = members.get_member(conn, member_code)
    detail = member_readiness(conn, member, _day(on_date))
    detail["compliance"] = member_compliance(conn, member, _day(on_date))
    detail["latest_checkin"] = wellness.latest_checkin(
        conn, records.record_id(member), on_or_before=_day(on_date)
    )
    return detail


def wellness_summary(
    conn: sqlite3.Connection,
    *,
    on_date: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """One-screen state: coverage, flags, stand-downs, exposure, violations."""
    on = _day(on_date)
    start, end = (
        wellness.window_dates(from_on, to_on)
        if (from_on or to_on)
        else (
            on - timedelta(days=27),
            on,
        )
    )
    if end < start:
        raise ValidationError("--to must not be before --from", code="window_invalid")
    rostered = conn.execute(
        "SELECT COUNT(DISTINCT a.member_id) AS n FROM assignments a "
        "JOIN shifts s ON s.id = a.shift_id "
        "WHERE a.status IN ('assigned', 'confirmed', 'completed') "
        "AND s.status != 'cancelled' AND date(s.starts_at) = ?",
        (on.isoformat(),),
    ).fetchone()
    missing = wellness.missing_checkins(conn, on_date=on.isoformat())
    rostered_count = int(rostered["n"])
    covered = rostered_count - len(missing)
    active_count = len(_active_members(conn))
    checked_in = conn.execute(
        "SELECT COUNT(*) AS n FROM wellness_checkins WHERE on_date = ?", (on.isoformat(),)
    ).fetchone()
    by_kind: dict[str, int] = {}
    for entry in exposure.exposure_totals(conn, from_on=start.isoformat(), to_on=end.isoformat()):
        kinds = entry["by_kind"]
        assert isinstance(kinds, dict)
        for kind, minutes in kinds.items():
            by_kind[kind] = by_kind.get(kind, 0) + int(minutes)
    violations = compliance_report(conn, on_date=on.isoformat(), violations_only=True)
    readiness = readiness_report(conn, on_date=on.isoformat())
    return {
        "on_date": on.isoformat(),
        "from_on": start.isoformat(),
        "to_on": end.isoformat(),
        "active_members": active_count,
        "checked_in": int(checked_in["n"]),
        "checkin_coverage_basis_points": (
            int(checked_in["n"]) * 10000 // active_count if active_count else 0
        ),
        "rostered_members": rostered_count,
        "rostered_checked_in": covered,
        "rostered_coverage_basis_points": (
            covered * 10000 // rostered_count if rostered_count else 10000
        ),
        "missing_checkins": len(missing),
        "flagged_members": len(fatigue_flags(conn, on_date=on.isoformat())),
        "active_standdowns": len(standdowns.active_on(conn, on_date=on.isoformat())),
        "exposure_minutes_by_kind": by_kind,
        "exposure_total_minutes": sum(by_kind.values()),
        "compliance_violation_members": len(violations),
        "readiness_counts": readiness["counts"],
    }
