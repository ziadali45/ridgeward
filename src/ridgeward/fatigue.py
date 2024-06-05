"""Fatigue flags and rest compliance from measured duty.

Duty is measured, not claimed: rostered shift assignments (assigned,
confirmed, or completed on a non-cancelled shift) plus field exposure
logs, merged so overlapping shift and exposure time counts once. All
arithmetic is exact minutes against the member's effective rest rule
(role row, else global, else the seeded defaults). Reports carry the
exact numbers behind every reason so a lead can defend the call.
"""

from __future__ import annotations

from datetime import date, timedelta

from ridgeward import records, rest_rules, timeutil, wellness_sleep
from ridgeward.fatigue_duty import Period as Period
from ridgeward.fatigue_duty import (
    _current_streak,
    _duty_by_member,
    _duty_days,
    _longest_run,
    _merge,
    _minutes,
    _shortest_gap,
)
from ridgeward.fatigue_duty import _Duty as _Duty


def report_day(value: str | None) -> date:
    return timeutil.parse_date(value, "on_date") if value else timeutil.today_utc()


def active_members(conn: records.Connection) -> list[dict[str, object]]:
    rows = conn.execute("SELECT * FROM members WHERE status = 'active' ORDER BY code").fetchall()
    return [records.row_dict(row, ("id", "code", "name", "role", "status")) for row in rows]




def _rule_for(conn: records.Connection, role: str) -> dict[str, object]:
    scope = role if role in ("lead", "patroller", "medic", "dispatcher") else "global"
    return rest_rules.effective_rest_rule(conn, scope)




def member_compliance(
    conn: records.Connection,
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
    until_7 = wellness_sleep.day_start(on + timedelta(days=1))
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
