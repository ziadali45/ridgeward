"""Fatigue flags and rest compliance from measured duty.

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
    members,
    records,
    rest_rules,
    timeutil,
    validation,
    wellness,
)
from ridgeward import vocab_wellness as vw

Period = tuple[datetime, datetime]


def report_day(value: str | None) -> date:
    return timeutil.parse_date(value, "on_date") if value else timeutil.today_utc()


def active_members(conn: sqlite3.Connection) -> list[dict[str, object]]:
    rows = conn.execute("SELECT * FROM members WHERE status = 'active' ORDER BY code").fetchall()
    return [records.row_dict(row, ("id", "code", "name", "role", "status")) for row in rows]


def _raw_duty(
    conn: sqlite3.Connection, member_pks: list[int], *, since: datetime, until: datetime
) -> dict[int, tuple[list[Period], list[Period]]]:
    """Shift and exposure periods per member, two queries for any roster.

    Periods come back unclipped; merging and window clipping happen
    in Python so one fetch serves every trailing window.
    """
    raw: dict[int, tuple[list[Period], list[Period]]] = {pk: ([], []) for pk in member_pks}
    if not member_pks:
        return raw
    placeholders = ", ".join("?" for _ in member_pks)
    window = (timeutil.format_datetime(until), timeutil.format_datetime(since))
    shift_rows = conn.execute(
        "SELECT a.member_id, s.starts_at, s.ends_at FROM assignments a "
        "JOIN shifts s ON s.id = a.shift_id "
        f"WHERE a.member_id IN ({placeholders}) "
        "AND a.status IN ('assigned', 'confirmed', 'completed') "
        "AND s.status != 'cancelled' AND s.starts_at < ? AND s.ends_at > ?",
        (*member_pks, *window),
    ).fetchall()
    for row in shift_rows:
        raw[int(row["member_id"])][0].append(
            (
                timeutil.parse_stored_datetime(str(row["starts_at"])),
                timeutil.parse_stored_datetime(str(row["ends_at"])),
            )
        )
    exposure_rows = conn.execute(
        "SELECT member_id, started_at, ended_at FROM exposure_logs "
        f"WHERE member_id IN ({placeholders}) "
        "AND started_at < ? AND ended_at > ?",
        (*member_pks, *window),
    ).fetchall()
    for row in exposure_rows:
        raw[int(row["member_id"])][1].append(
            (
                timeutil.parse_stored_datetime(str(row["started_at"])),
                timeutil.parse_stored_datetime(str(row["ended_at"])),
            )
        )
    return raw


def _merge(raw: list[Period], since: datetime, until: datetime) -> list[Period]:
    """Clip periods to a window and merge overlaps so time counts once."""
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


def duty_periods(
    conn: sqlite3.Connection, member_pk: int, *, since: datetime, until: datetime
) -> list[Period]:
    """Merged duty periods (shifts + exposure) intersecting a window."""
    shifts, exposure = _raw_duty(conn, [member_pk], since=since, until=until)[member_pk]
    return _merge(shifts + exposure, since, until)


def duty_periods_by_member(
    conn: sqlite3.Connection, member_pks: list[int], *, since: datetime, until: datetime
) -> dict[int, list[Period]]:
    """Merged duty periods for a whole roster in two queries."""
    raw = _raw_duty(conn, member_pks, since=since, until=until)
    return {pk: _merge(shifts + exposure, since, until) for pk, (shifts, exposure) in raw.items()}


def _minutes(periods: list[Period]) -> int:
    return sum(int((end - start).total_seconds()) // 60 for start, end in periods)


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


# One member's measured duty: merged 28-day periods plus the
# shift/exposure split of trailing-7d minutes, fetched in batch.
_Duty = tuple[list[Period], int, int]


def _duty_by_member(conn: sqlite3.Connection, member_pks: list[int], on: date) -> dict[int, _Duty]:
    """Measured duty for a roster: two queries however large it is."""
    until = wellness.day_start(on + timedelta(days=1))
    since_28 = until - timedelta(days=28)
    since_7 = until - timedelta(days=7)
    raw = _raw_duty(conn, member_pks, since=since_28, until=until)

    def clipped_minutes(periods: list[Period]) -> int:
        return sum(
            _minutes([(max(start, since_7), min(end, until))])
            for start, end in periods
            if end > since_7 and start < until
        )

    return {
        pk: (
            _merge(shifts + exposure, since_28, until),
            clipped_minutes(shifts),
            clipped_minutes(exposure),
        )
        for pk, (shifts, exposure) in raw.items()
    }


def member_compliance(
    conn: sqlite3.Connection,
    member: dict[str, object],
    on: date,
    duty: _Duty | None = None,
    rule: dict[str, object] | None = None,
) -> dict[str, object]:
    """One member's measured duty against their rest rule, exact minutes."""
    member_pk = records.record_id(member)
    if rule is None:
        rule = _rule_for(conn, str(member["role"]))
    if duty is None:
        duty = _duty_by_member(conn, [member_pk], on)[member_pk]
    periods_28, shift_minutes_7, exposure_minutes_7 = duty
    until_7 = wellness.day_start(on + timedelta(days=1))
    periods_7 = _merge(periods_28, until_7 - timedelta(days=7), until_7)
    minutes_7 = _minutes(periods_7)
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
        "shift_minutes_7d": shift_minutes_7,
        "exposure_minutes_7d": exposure_minutes_7,
        "duty_periods_28d": len(periods_28),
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
    on = report_day(on_date)
    if member_code:
        member = members.get_member(conn, member_code)
        rows = [member_compliance(conn, member, on)]
    else:
        roster = active_members(conn)
        duty = _duty_by_member(conn, [records.record_id(m) for m in roster], on)
        rules: dict[str, dict[str, object]] = {}
        rows = []
        for member in roster:
            role = str(member["role"])
            if role not in rules:
                rules[role] = _rule_for(conn, role)
            rows.append(
                member_compliance(
                    conn,
                    member,
                    on,
                    duty=duty[records.record_id(member)],
                    rule=rules[role],
                )
            )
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
    on = report_day(on_date)
    override = validation.optional_int(max_hours_7d, "max_hours_7d", minimum=1, maximum=168)
    roster = active_members(conn)
    pks = [records.record_id(member) for member in roster]
    checkins = wellness.latest_checkins(conn, pks, on_or_before=on)
    until = wellness.day_start(on + timedelta(days=1))
    periods = duty_periods_by_member(conn, pks, since=until - timedelta(days=7), until=until)
    rules: dict[str, dict[str, object]] = {}
    flagged: list[dict[str, object]] = []
    for member in roster:
        member_pk = records.record_id(member)
        reasons: list[dict[str, object]] = []
        checkin = checkins.get(member_pk)
        if checkin is not None:
            reasons.extend(_checkin_reasons(checkin, on))
        minutes_7 = _minutes(periods[member_pk])
        if override is not None:
            cap = override * 60
        else:
            role = str(member["role"])
            if role not in rules:
                rules[role] = _rule_for(conn, role)
            cap = int(str(rules[role]["max_hours_7d"])) * 60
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
