"""Readiness levels and the one-screen wellness summary.

Readiness combines the latest check-in, trailing duty against the
rest cap, rest violations, and any active stand-down into
green/amber/red with explicit reasons. The summary aggregates
coverage, flags, stand-downs, exposure, and violations for a lead
starting a shift.
"""

from __future__ import annotations

from datetime import date, timedelta

from ridgeward import (
    exposure_reports,
    fatigue,
    fatigue_flags,
    members,
    records,
    standdowns,
    timeutil,
    wellness,
    wellness_trends,
)
from ridgeward import vocab_wellness as vw
from ridgeward.errors import ValidationError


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
    violations = records.dict_list(compliance["violations"], "compliance violations")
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
    detail = member_readiness(conn, member, fatigue.report_day(on_date))
    detail["compliance"] = fatigue.member_compliance(conn, member, fatigue.report_day(on_date))
    detail["latest_checkin"] = wellness.latest_checkin(
        conn, records.record_id(member), on_or_before=fatigue.report_day(on_date)
    )
    return detail


def wellness_summary(
    conn: records.Connection,
    *,
    on_date: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """One-screen state: coverage, flags, stand-downs, exposure, violations."""
    on = fatigue.report_day(on_date)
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
    missing = wellness_trends.missing_checkins(conn, on_date=on.isoformat())
    rostered_count = int(rostered["n"])
    covered = rostered_count - len(missing)
    active_count = len(fatigue.active_members(conn))
    checked_in = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(sleep_minutes), 0) AS sleep_total, "
        "COALESCE(SUM(illness), 0) AS illness_total "
        "FROM wellness_checkins WHERE on_date = ?",
        (on.isoformat(),),
    ).fetchone()
    by_kind: dict[str, int] = {}
    for entry in exposure_reports.exposure_totals(
        conn, from_on=start.isoformat(), to_on=end.isoformat()
    ):
        for kind, minutes in records.int_dict(entry["by_kind"], "exposure by_kind").items():
            by_kind[kind] = by_kind.get(kind, 0) + minutes
    violations = fatigue_flags.compliance_report(conn, on_date=on.isoformat(), violations_only=True)
    readiness = readiness_report(conn, on_date=on.isoformat())
    return {
        "on_date": on.isoformat(),
        "from_on": start.isoformat(),
        "to_on": end.isoformat(),
        "active_members": active_count,
        "checked_in": int(checked_in["n"]),
        "avg_sleep_minutes_x100": (
            int(checked_in["sleep_total"]) * 100 // int(checked_in["n"])
            if int(checked_in["n"])
            else None
        ),
        "illness_count": int(checked_in["illness_total"]),
        "checkin_coverage_basis_points": (
            int(checked_in["n"]) * 10000 // active_count if active_count else 0
        ),
        "rostered_members": rostered_count,
        "rostered_checked_in": covered,
        "rostered_coverage_basis_points": (
            covered * 10000 // rostered_count if rostered_count else 10000
        ),
        "missing_checkins": len(missing),
        "flagged_members": len(fatigue_flags.fatigue_flags(conn, on_date=on.isoformat())),
        "active_standdowns": len(standdowns.active_on(conn, on_date=on.isoformat())),
        "exposure_minutes_by_kind": by_kind,
        "exposure_total_minutes": sum(by_kind.values()),
        "compliance_violation_members": len(violations),
        "readiness_counts": readiness["counts"],
    }
