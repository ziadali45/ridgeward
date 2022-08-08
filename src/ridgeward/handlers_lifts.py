"""Handlers for lift-operations commands.

Declared as data through the shared handler factories; only the
composed lift detail view and the downtime negative rule stay
explicit. Problem reports -- missing checks, due inspections, the
summary's attention count, downtime, wind holds -- exit 1 when they
find something to act on.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_common as hc
from ridgeward import (
    lift_checks,
    lift_defects,
    lift_inspections,
    lift_operations,
    lift_register,
    lift_reports,
)
from ridgeward.config import Settings
from ridgeward.store import Store

cmd_lift_add = hc.write(
    lift_register.create_lift,
    fields=(
        "code",
        hc.ZONE,
        "name kind capacity_per_hour length_m vertical_m carriers wind_limit_kmh "
        "installed_on",
        hc.NOTES,
    ),
)
cmd_lift_list = hc.read(
    lift_register.list_lifts, fields=("status kind", hc.ZONE, "search as_of")
)
cmd_lift_status = hc.write(lift_register.set_lift_status, positional=("code", "status"))
cmd_lift_update = hc.write(
    lift_register.update_lift,
    positional=("code",),
    fields=("name capacity_per_hour carriers wind_limit_kmh notes",),
)


def cmd_lift_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    lift = lift_register.get_lift(store.conn, args.code)
    lift["defects"] = lift_defects.list_defects(store.conn, lift_code=args.code)
    lift["checks"] = lift_checks.list_checks(store.conn, lift_code=args.code)
    lift["inspections"] = lift_inspections.list_inspections(store.conn, lift_code=args.code)
    lift["operations"] = lift_operations.list_operations(store.conn, lift_code=args.code)
    return lift, 0


cmd_check_record = hc.write(
    lift_checks.record_check,
    fields=(
        ("lift_code", "lift"),
        ("checker_code", "checker"),
        "results checked_at",
        hc.NOTES,
    ),
)
cmd_check_list = hc.read(
    lift_checks.list_checks,
    fields=(("lift_code", "lift"), "result from_on to_on"),
)
cmd_check_show = hc.read(lift_checks.get_check, positional=("check_id",))
cmd_checks_missing = hc.read(
    lift_checks.checks_missing, fields=("as_of",), negative=hc.rows_negative
)

cmd_defect_add = hc.write(
    lift_defects.create_defect,
    fields=(
        "code",
        ("lift_code", "lift"),
        "title severity",
        ("reported_by_code", "reported_by"),
        "reported_at",
        hc.NOTES,
    ),
)
cmd_defect_list = hc.read(
    lift_defects.list_defects,
    fields=(("lift_code", "lift"), "status severity open_only search"),
    negative=hc.flag_rows_negative("open_only"),
)
cmd_defect_show = hc.read(lift_defects.get_defect, positional=("code",))
cmd_defect_advance = hc.write(
    lift_defects.advance_defect, positional=("code", "status"), fields=("at resolution",)
)

cmd_inspection_record = hc.write(
    lift_inspections.record_inspection,
    fields=(
        ("lift_code", "lift"),
        ("inspector_code", "inspector"),
        "kind result inspected_on at",
        hc.NOTES,
    ),
)
cmd_inspection_list = hc.read(
    lift_inspections.list_inspections,
    fields=(("lift_code", "lift"), "kind result"),
)
cmd_inspections_due = hc.read(
    lift_inspections.inspections_due, fields=("as_of",), negative=hc.rows_negative
)

cmd_open = hc.write(
    lift_operations.open_lift,
    positional=("code",),
    fields=(("operator_code", "operator"), "at wind_kmh", hc.NOTES),
)
cmd_close = hc.write(lift_operations.close_lift, positional=("code",), fields=("at reason",))
cmd_hold = hc.write(
    lift_operations.hold_lift, positional=("code",), fields=("wind_kmh reason at",)
)
cmd_resume = hc.write(lift_operations.resume_lift, positional=("code",), fields=("at",))
cmd_log_list = hc.read(
    lift_operations.list_operations,
    fields=(("lift_code", "lift"), "status from_on to_on"),
)

cmd_ops_summary = hc.read(
    lift_reports.summary, fields=("as_of",), negative=hc.key_negative("attention")
)


def _downtime_negative(payload: object, _args: argparse.Namespace) -> bool:
    """Downtime is negative when any lift lost running minutes."""
    return isinstance(payload, list) and any(
        isinstance(row, dict) and int(str(row.get("downtime_minutes", 0))) > 0
        for row in payload
    )


cmd_downtime = hc.read(
    lift_reports.downtime,
    fields=(("lift_code", "lift"), "from_on to_on"),
    negative=_downtime_negative,
)
cmd_wind_holds = hc.read(
    lift_reports.wind_holds,
    fields=(("lift_code", "lift"), "from_on to_on"),
    negative=hc.rows_negative,
)
