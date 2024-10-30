"""Handlers for wellness: check-ins, exposure, fatigue, stand-downs.

Declared as data through the shared handler factories. Report leaves
that surface a problem (missing check-ins, flags, violations, red
readiness, active stand-downs) exit 1 so scripts can gate on them.
"""

from __future__ import annotations

import argparse

from ridgeward import (
    exposure,
    exposure_reports,
    fatigue_flags,
    readiness,
    standdown_clear,
    standdowns,
    wellness,
    wellness_sleep,
    wellness_submit,
    wellness_summary,
    wellness_trends,
)
from ridgeward import handlers_common as hc


def _any_violation(payload: object, _args: argparse.Namespace) -> bool:
    return isinstance(payload, list) and any(
        isinstance(row, dict) and not row.get("compliant", True) for row in payload
    )


def _any_red(payload: object, _args: argparse.Namespace) -> bool:
    if isinstance(payload, dict):
        counts = payload.get("counts")
        if isinstance(counts, dict):
            return bool(counts.get("red"))
        return payload.get("readiness") == "red"
    return False


def _summary_negative(payload: object, _args: argparse.Namespace) -> bool:
    return isinstance(payload, dict) and bool(
        payload.get("flagged_members")
        or payload.get("compliance_violation_members")
        or payload.get("missing_checkins")
    )


cmd_checkin = hc.write(
    wellness_submit.submit_checkin,
    fields=(
        ("member_code", "member"),
        "on_date sleep_minutes fatigue soreness illness",
        hc.NOTES,
    ),
)
cmd_checkin_list = hc.read(
    wellness.list_checkins,
    fields=(("member_code", "member"), "on_date from_on to_on illness_only min_fatigue"),
)
cmd_checkin_show = hc.read(wellness.get_checkin, positional="member_code", fields=("on_date",))
cmd_checkin_history = hc.read(
    wellness_trends.checkin_history, positional="member_code", fields=("from_on to_on",)
)
cmd_checkin_trends = hc.read(
    wellness_trends.checkin_trends, positional="member_code", fields=("from_on to_on",)
)
cmd_checkin_missing = hc.read(
    wellness_trends.missing_checkins, fields=("on_date",), negative=hc.rows_negative
)
cmd_exposure_add = hc.write(
    exposure.add_exposure,
    fields=(
        ("member_code", "member"),
        "kind started_at ended_at",
        hc.ZONE,
        "altitude_m temperature_c_x10",
        hc.NOTES,
    ),
)
cmd_exposure_list = hc.read(
    exposure.list_exposure,
    fields=(("member_code", "member"), hc.ZONE, "kind from_on to_on min_minutes"),
)
cmd_exposure_totals = hc.read(
    exposure_reports.exposure_totals,
    fields=("from_on to_on", ("member_code", "member")),
)
cmd_exposure_zones = hc.read(exposure_reports.exposure_by_zone, fields=("from_on to_on",))
cmd_flags = hc.read(
    fatigue_flags.fatigue_flags, fields=("on_date max_hours_7d",), negative=hc.rows_negative
)
cmd_compliance = hc.read(
    fatigue_flags.compliance_report,
    fields=("on_date", ("member_code", "member"), "violations_only"),
    negative=_any_violation,
)
cmd_readiness = hc.read(readiness.readiness_report, fields=("on_date",), negative=_any_red)
cmd_readiness_show = hc.read(
    readiness.readiness_show,
    positional="member_code",
    fields=("on_date",),
    negative=_any_red,
)
cmd_standdown_add = hc.write(
    standdowns.create_standdown,
    fields=(
        "code",
        ("member_code", "member"),
        ("ordered_by_code", "ordered_by"),
        "starts_on ends_on reason",
        hc.NOTES,
    ),
)
cmd_standdown_list = hc.read(
    standdowns.list_standdowns,
    fields=(("member_code", "member"), "status reason as_of"),
)
cmd_standdown_show = hc.read(standdowns.get_standdown, positional="code", fields=("as_of",))
cmd_standdown_clear = hc.write(
    standdown_clear.clear_standdown,
    positional="code",
    fields=(("cleared_by_code", "cleared_by"), "cleared_on"),
)
cmd_standdown_active = hc.read(standdowns.active_on, fields=("on_date",), negative=hc.rows_negative)
cmd_summary = hc.read(
    wellness_summary.wellness_summary,
    fields=("on_date from_on to_on",),
    negative=_summary_negative,
)
cmd_sleep_debt = hc.read(
    wellness_sleep.sleep_debt,
    fields=("on_date days target_minutes flag_debt_minutes",),
    negative=hc.key_negative("flagged_count"),
)
