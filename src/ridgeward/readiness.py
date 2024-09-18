"""Readiness levels for patrol members.

Readiness combines the latest check-in, trailing duty against the
rest cap, rest violations, and any active stand-down into
green/amber/red with explicit reasons. The one-screen roster
summary lives in ``wellness_summary``.
"""

from __future__ import annotations

from datetime import date

from ridgeward import (
    fatigue,
    fatigue_flags,
    members,
    readiness_reasons,
    records,
    standdowns,
    wellness,
)
from ridgeward import vocab_wellness as vw


def member_readiness(
    conn: records.Connection,
    member: dict[str, object],
    on: date,
    *,
    compliance: dict[str, object] | None = None,
    checkin: dict[str, object] | None = None,
    standdown: dict[str, object] | None = None,
    precomputed: bool = False,
) -> dict[str, object]:
    """Green/amber/red with explicit reasons; red beats amber beats green."""
    member_pk = records.record_id(member)
    if not precomputed:
        compliance = fatigue.member_compliance(conn, member, on)
        checkin = wellness.latest_checkin(conn, member_pk, on_or_before=on)
        standdown = standdowns.active_standdown_on(conn, member_pk, on)
    if compliance is None:
        compliance = fatigue.member_compliance(conn, member, on)
    red, amber = readiness_reasons.checkin_reasons(checkin, on)
    if standdown is not None:
        red.insert(
            0,
            {
                "reason": "stand_down_active",
                "standdown_code": standdown["code"],
                "ends_on": standdown["ends_on"],
            },
        )
    minutes_7 = int(str(compliance["minutes_7d"]))
    cap_7 = int(str(compliance["cap_7d_minutes"]))
    duty_red, duty_amber = readiness_reasons.duty_reasons(compliance, minutes_7, cap_7)
    red.extend(duty_red)
    amber.extend(duty_amber)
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


def readiness_report(conn: records.Connection, *, on_date: str | None = None) -> dict[str, object]:
    on = fatigue.report_day(on_date)
    roster = fatigue.active_members(conn)
    compliance = {
        str(row["member_code"]): row
        for row in fatigue_flags.compliance_report(conn, on_date=on.isoformat())
    }
    checkins = wellness.latest_checkins(
        conn, [records.record_id(member) for member in roster], on_or_before=on
    )
    standdown_by_member: dict[str, dict[str, object]] = {}
    for order in standdowns.active_on(conn, on_date=on.isoformat()):
        code = str(order["member_code"])
        current = standdown_by_member.get(code)
        if current is None or (str(order["starts_on"]), str(order["code"])) < (
            str(current["starts_on"]),
            str(current["code"]),
        ):
            standdown_by_member[code] = order
    rows = [
        member_readiness(
            conn,
            member,
            on,
            compliance=compliance[str(member["code"])],
            checkin=checkins.get(records.record_id(member)),
            standdown=standdown_by_member.get(str(member["code"])),
            precomputed=True,
        )
        for member in roster
    ]
    counts = {
        level: sum(1 for row in rows if row["readiness"] == level) for level in vw.READINESS_LEVELS
    }
    return {"on_date": on.isoformat(), "counts": counts, "members": rows}


def readiness_show(
    conn: records.Connection, member_code: str, *, on_date: str | None = None
) -> dict[str, object]:
    member = members.get_member(conn, member_code)
    on = fatigue.report_day(on_date)
    detail = member_readiness(conn, member, on)
    detail["compliance"] = fatigue.member_compliance(conn, member, on)
    detail["latest_checkin"] = wellness.latest_checkin(
        conn, records.record_id(member), on_or_before=on
    )
    return detail
