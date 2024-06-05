"""Fatigue flags and the rest-compliance report.

The roster-wide answers built on measured duty in ``fatigue``: the
compliance report over every active member, and the fatigue flags
that add check-in, sleep, and exposure reasons beside the duty
numbers, each carrying the exact figures behind the call.
"""

from __future__ import annotations

from datetime import date, timedelta

from ridgeward import members, records, timeutil, validation, wellness, wellness_sleep
from ridgeward import vocab_wellness as vw
from ridgeward.fatigue import _rule_for, active_members, member_compliance, report_day
from ridgeward.fatigue_duty import _duty_by_member, _minutes, duty_periods_by_member


def compliance_report(
    conn: records.Connection,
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
    conn: records.Connection,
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
    until = wellness_sleep.day_start(on + timedelta(days=1))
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
