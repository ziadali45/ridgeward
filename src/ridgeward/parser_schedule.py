"""Argument definitions for the patrol scheduling group."""

from __future__ import annotations

import argparse

from ridgeward import handlers_schedule, vocab


def add_schedule_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    group = sub.add_parser("schedule", help="coverage requirements, availability, and plans")
    g = group.add_subparsers(dest="schedule_command", required=True)

    requirement_add = g.add_parser("requirement-add", help="declare a coverage requirement")
    requirement_add.add_argument("code")
    requirement_add.add_argument("--zone", required=True)
    requirement_add.add_argument("--role", required=True, choices=vocab.SCHEDULE_ROLES)
    requirement_add.add_argument("--min-count", type=int, default=1)
    requirement_add.add_argument("--weekdays", help="comma list like mon,wed,fri")
    requirement_add.add_argument("--starts-on")
    requirement_add.add_argument("--ends-on")
    requirement_add.add_argument("--start-time", default="08:00")
    requirement_add.add_argument("--end-time", default="16:00")
    requirement_add.add_argument("--priority", default="normal", choices=vocab.SCHEDULE_PRIORITIES)
    requirement_add.add_argument("--notes")
    requirement_add.set_defaults(handler=handlers_schedule.cmd_requirement_add)

    requirement_list = g.add_parser("requirement-list", help="list coverage requirements")
    requirement_list.add_argument("--zone")
    requirement_list.add_argument("--role", choices=vocab.SCHEDULE_ROLES)
    requirement_list.add_argument("--status", choices=vocab.REQUIREMENT_STATUSES)
    requirement_list.add_argument("--priority", choices=vocab.SCHEDULE_PRIORITIES)
    requirement_list.set_defaults(handler=handlers_schedule.cmd_requirement_list)

    requirement_show = g.add_parser("requirement-show", help="show one coverage requirement")
    requirement_show.add_argument("code")
    requirement_show.set_defaults(handler=handlers_schedule.cmd_requirement_show)

    requirement_status = g.add_parser(
        "requirement-status", help="activate or suspend a requirement"
    )
    requirement_status.add_argument("code")
    requirement_status.add_argument("status", choices=vocab.REQUIREMENT_STATUSES)
    requirement_status.set_defaults(handler=handlers_schedule.cmd_requirement_status)

    availability_add = g.add_parser("availability-add", help="declare member availability")
    availability_add.add_argument("--member", required=True)
    availability_add.add_argument("--date", required=True)
    availability_add.add_argument(
        "--kind", required=True, choices=vocab.SCHEDULE_AVAILABILITY_KINDS
    )
    availability_add.add_argument("--start-time")
    availability_add.add_argument("--end-time")
    availability_add.add_argument("--notes")
    availability_add.set_defaults(handler=handlers_schedule.cmd_availability_add)

    availability_list = g.add_parser("availability-list", help="list availability declarations")
    availability_list.add_argument("--member")
    availability_list.add_argument("--date")
    availability_list.add_argument("--kind", choices=vocab.SCHEDULE_AVAILABILITY_KINDS)
    availability_list.set_defaults(handler=handlers_schedule.cmd_availability_list)

    availability_remove = g.add_parser("availability-remove", help="remove a declaration by id")
    availability_remove.add_argument("id", type=int)
    availability_remove.set_defaults(handler=handlers_schedule.cmd_availability_remove)

    rest_set = g.add_parser("rest-set", help="set rest limits for a role or globally")
    rest_set.add_argument("--role", default="global", choices=vocab.REST_RULE_SCOPES)
    rest_set.add_argument("--min-rest-hours", type=int)
    rest_set.add_argument("--max-consecutive-days", type=int)
    rest_set.add_argument("--max-hours-7d", type=int)
    rest_set.set_defaults(handler=handlers_schedule.cmd_rest_set)

    rest_list = g.add_parser("rest-list", help="effective rest rules per role")
    rest_list.set_defaults(handler=handlers_schedule.cmd_rest_list)

    plan_generate = g.add_parser("plan-generate", help="generate a draft plan for a date range")
    plan_generate.add_argument("code")
    plan_generate.add_argument("--starts-on", required=True)
    plan_generate.add_argument("--ends-on")
    plan_generate.add_argument("--notes")
    plan_generate.set_defaults(handler=handlers_schedule.cmd_plan_generate)

    plan_list = g.add_parser("plan-list", help="list schedule plans")
    plan_list.add_argument("--status", choices=vocab.PLAN_STATUSES)
    plan_list.set_defaults(handler=handlers_schedule.cmd_plan_list)

    plan_show = g.add_parser("plan-show", help="show a plan and its seats")
    plan_show.add_argument("code")
    plan_show.set_defaults(handler=handlers_schedule.cmd_plan_show)

    plan_approve = g.add_parser("plan-approve", help="approve a draft into real shifts")
    plan_approve.add_argument("code")
    plan_approve.add_argument("--force", action="store_true", help="approve despite blocking gaps")
    plan_approve.set_defaults(handler=handlers_schedule.cmd_plan_approve)

    plan_discard = g.add_parser("plan-discard", help="discard a draft plan")
    plan_discard.add_argument("code")
    plan_discard.set_defaults(handler=handlers_schedule.cmd_plan_discard)

    plan_explain = g.add_parser("plan-explain", help="why each candidate was picked or rejected")
    plan_explain.add_argument("code")
    plan_explain.add_argument("--requirement", required=True)
    plan_explain.add_argument("--date", required=True)
    plan_explain.set_defaults(handler=handlers_schedule.cmd_plan_explain)

    plan_fairness = g.add_parser("plan-fairness", help="planned hours spread across members")
    plan_fairness.add_argument("code")
    plan_fairness.set_defaults(handler=handlers_schedule.cmd_plan_fairness)

    plan_coverage = g.add_parser("plan-coverage", help="filled versus required by zone and role")
    plan_coverage.add_argument("code")
    plan_coverage.set_defaults(handler=handlers_schedule.cmd_plan_coverage)

    plan_gaps = g.add_parser("plan-gaps", help="unfilled seats with rejection counts")
    plan_gaps.add_argument("code")
    plan_gaps.set_defaults(handler=handlers_schedule.cmd_plan_gaps)
