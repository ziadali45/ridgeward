"""Reason builders behind member readiness levels.

Each builder returns (red, amber) reason lists for one input --
the latest wellness check-in, and trailing duty against the rest
cap -- so the readiness verdict itself stays a short composition
with red beating amber beating green.
"""

from __future__ import annotations

from datetime import date

from ridgeward import records, timeutil
from ridgeward import vocab_wellness as vw


def checkin_reasons(
    checkin: dict[str, object] | None, on: date
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Red/amber reasons from the latest check-in, or its absence."""
    red: list[dict[str, object]] = []
    amber: list[dict[str, object]] = []
    if checkin is None:
        amber.append({"reason": "no_checkin"})
        return red, amber
    age = (on - timeutil.parse_stored_date(str(checkin["on_date"]))).days
    if age > vw.CHECKIN_RECENT_DAYS:
        amber.append(
            {"reason": "checkin_stale", "on_date": checkin["on_date"], "age_days": age}
        )
        return red, amber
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
    return red, amber


def duty_reasons(
    compliance: dict[str, object], minutes_7: int, cap_7: int
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Red/amber reasons from trailing duty hours and rest violations."""
    red: list[dict[str, object]] = []
    amber: list[dict[str, object]] = []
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
    return red, amber


