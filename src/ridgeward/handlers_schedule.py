"""Handlers for patrol scheduling inputs, plans, and plan reports.

Declared as data through the shared handler factories; only the two
reports whose negative answer needs inspection stay explicit.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_common as hc
from ridgeward import (
    rest_rules,
    schedule_lifecycle,
    schedule_plan,
    schedule_reports,
    scheduling,
    scheduling_availability,
)
from ridgeward.config import Settings
from ridgeward.store import Store

cmd_requirement_add = hc.write(
    scheduling.create_requirement,
    fields=(
        "code",
        hc.ZONE,
        "role min_count weekdays starts_on ends_on start_time end_time priority",
        hc.NOTES,
    ),
)
cmd_requirement_list = hc.read(
    scheduling.list_requirements,
    fields=(hc.ZONE, "role status priority"),
)
cmd_requirement_show = hc.read(scheduling.show_requirement, positional="code")
cmd_requirement_status = hc.write(scheduling.set_requirement_status, positional="code status")
cmd_availability_add = hc.write(
    scheduling_availability.add_availability,
    fields=(
        ("member_code", "member"),
        ("on_date", "date"),
        "kind start_time end_time",
        hc.NOTES,
    ),
)
cmd_availability_list = hc.read(
    scheduling_availability.list_availability,
    fields=(("member_code", "member"), ("on_date", "date"), "kind"),
)
cmd_availability_remove = hc.write(scheduling_availability.remove_availability, positional="id")
cmd_rest_set = hc.write(
    rest_rules.set_rest_rule,
    fields=("role min_rest_hours max_consecutive_days max_hours_7d",),
)
cmd_rest_list = hc.read(rest_rules.list_rest_rules)
cmd_plan_generate = hc.write(
    schedule_plan.generate_plan,
    fields=("code starts_on ends_on", hc.NOTES),
    negative=hc.key_negative("unfilled"),
)
cmd_plan_list = hc.read(schedule_plan.list_plans, fields=("status",))
cmd_plan_show = hc.read(
    schedule_plan.show_plan, positional="code", negative=hc.key_negative("unfilled")
)
cmd_plan_approve = hc.write(
    schedule_lifecycle.approve_plan,
    positional="code",
    fields=("force",),
    negative=hc.key_negative("unfilled"),
)
cmd_plan_discard = hc.write(schedule_lifecycle.discard_plan, positional="code")
cmd_plan_fairness = hc.read(schedule_reports.fairness_report, positional="code")
cmd_plan_gaps = hc.read(schedule_reports.gaps_report, positional="code", negative=hc.rows_negative)


def cmd_plan_explain(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    explanation = schedule_lifecycle.explain_slot(
        store.conn, args.code, requirement_code=args.requirement, on_date=args.date
    )
    seats = explanation["seats"]
    unfilled = isinstance(seats, list) and any(
        isinstance(seat, dict) and seat.get("status") == "unfilled" for seat in seats
    )
    return explanation, 1 if unfilled else 0


def cmd_plan_coverage(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    rows = schedule_reports.coverage_report(store.conn, args.code)
    return rows, 1 if any(int(str(row["unfilled"])) for row in rows) else 0
