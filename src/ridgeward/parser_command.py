"""Argument definitions for command, helicopter, and permit groups."""

from __future__ import annotations

import argparse

from ridgeward import handlers_command, handlers_permit, vocab


def add_command_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    group = sub.add_parser("command", help="incident command posts, roles, and orders")
    g = group.add_subparsers(dest="command_command", required=True)

    post_add = g.add_parser("post-add", help="create a command post for an incident")
    post_add.add_argument("code")
    post_add.add_argument("--incident", required=True)
    post_add.add_argument("--name", required=True)
    post_add.add_argument("--location")
    post_add.add_argument("--notes")
    post_add.set_defaults(handler=handlers_command.cmd_post_add)

    post_list = g.add_parser("post-list", help="list command posts")
    post_list.add_argument("--status", choices=vocab.COMMAND_POST_STATUSES)
    post_list.add_argument("--incident")
    post_list.set_defaults(handler=handlers_command.cmd_post_list)

    post_show = g.add_parser("post-show", help="show one command post")
    post_show.add_argument("code")
    post_show.set_defaults(handler=handlers_command.cmd_post_show)

    post_status = g.add_parser("post-status", help="activate or demobilize a post")
    post_status.add_argument("code")
    post_status.add_argument("status", choices=vocab.COMMAND_POST_STATUSES)
    post_status.set_defaults(handler=handlers_command.cmd_post_status)

    role_assign = g.add_parser("role-assign", help="assign a command role")
    role_assign.add_argument("--post", required=True)
    role_assign.add_argument("--role", required=True, choices=vocab.COMMAND_ROLES)
    role_assign.add_argument("--member")
    role_assign.add_argument("--agency")
    role_assign.add_argument("--notes")
    role_assign.set_defaults(handler=handlers_command.cmd_role_assign)

    role_relieve = g.add_parser("role-relieve", help="relieve a command role holder")
    role_relieve.add_argument("--post", required=True)
    role_relieve.add_argument("--role", required=True, choices=vocab.COMMAND_ROLES)
    role_relieve.set_defaults(handler=handlers_command.cmd_role_relieve)

    role_list = g.add_parser("role-list", help="list command role holders")
    role_list.add_argument("--post", required=True)
    role_list.add_argument("--include-relieved", action="store_true")
    role_list.set_defaults(handler=handlers_command.cmd_role_list)

    period_add = g.add_parser("period-add", help="add an operational period")
    period_add.add_argument("--post", required=True)
    period_add.add_argument("--starts-at", required=True)
    period_add.add_argument("--ends-at", required=True)
    period_add.set_defaults(handler=handlers_command.cmd_period_add)

    period_status = g.add_parser("period-status", help="activate or close a period")
    period_status.add_argument("--post", required=True)
    period_status.add_argument("--number", type=int, required=True)
    period_status.add_argument("status", choices=vocab.PERIOD_STATUSES)
    period_status.set_defaults(handler=handlers_command.cmd_period_status)

    period_list = g.add_parser("period-list", help="list operational periods")
    period_list.add_argument("--post", required=True)
    period_list.set_defaults(handler=handlers_command.cmd_period_list)

    objective_add = g.add_parser("objective-add", help="add a period objective")
    objective_add.add_argument("--post", required=True)
    objective_add.add_argument("--period", type=int, required=True)
    objective_add.add_argument("--text", required=True)
    objective_add.add_argument("--priority", default="normal", choices=vocab.OBJECTIVE_PRIORITIES)
    objective_add.set_defaults(handler=handlers_command.cmd_objective_add)

    objective_status = g.add_parser("objective-status", help="mark an objective met/dropped")
    objective_status.add_argument("objective_id", type=int)
    objective_status.add_argument("status", choices=vocab.OBJECTIVE_STATUSES)
    objective_status.set_defaults(handler=handlers_command.cmd_objective_status)

    objective_list = g.add_parser("objective-list", help="list period objectives")
    objective_list.add_argument("--post", required=True)
    objective_list.add_argument("--period", type=int, required=True)
    objective_list.add_argument("--status", choices=vocab.OBJECTIVE_STATUSES)
    objective_list.set_defaults(handler=handlers_command.cmd_objective_list)

    order_add = g.add_parser("order-add", help="request a resource")
    order_add.add_argument("code")
    order_add.add_argument("--post", required=True)
    order_add.add_argument("--kind", required=True, choices=vocab.RESOURCE_KINDS)
    order_add.add_argument("--description", required=True)
    order_add.add_argument("--quantity", type=int, default=1)
    order_add.add_argument("--priority", default="normal", choices=vocab.OBJECTIVE_PRIORITIES)
    order_add.add_argument("--needed-by")
    order_add.add_argument("--notes")
    order_add.set_defaults(handler=handlers_command.cmd_order_add)

    order_advance = g.add_parser("order-advance", help="move a resource order")
    order_advance.add_argument("code")
    order_advance.add_argument("status", choices=vocab.RESOURCE_ORDER_STATUSES)
    order_advance.set_defaults(handler=handlers_command.cmd_order_advance)

    order_list = g.add_parser("order-list", help="list resource orders")
    order_list.add_argument("--post")
    order_list.add_argument("--status", choices=vocab.RESOURCE_ORDER_STATUSES)
    order_list.add_argument("--kind", choices=vocab.RESOURCE_KINDS)
    order_list.set_defaults(handler=handlers_command.cmd_order_list)

    summary = g.add_parser("summary", help="command summary")
    summary.set_defaults(handler=handlers_command.cmd_command_summary)


def add_heli_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    group = sub.add_parser("heli", help="helicopter landing zones and flight requests")
    g = group.add_subparsers(dest="heli_command", required=True)

    lz_add = g.add_parser("lz-add", help="add a landing zone")
    lz_add.add_argument("code")
    lz_add.add_argument("--name", required=True)
    lz_add.add_argument("--zone")
    lz_add.add_argument("--elevation-m", type=int)
    lz_add.add_argument("--surface", default="snow", choices=vocab.LANDING_ZONE_SURFACES)
    lz_add.add_argument("--max-weight-kg", type=int, default=6000)
    lz_add.add_argument("--notes")
    lz_add.set_defaults(handler=handlers_command.cmd_lz_add)

    lz_list = g.add_parser("lz-list", help="list landing zones")
    lz_list.add_argument("--status", choices=vocab.LANDING_ZONE_STATUSES)
    lz_list.set_defaults(handler=handlers_command.cmd_lz_list)

    lz_show = g.add_parser("lz-show", help="show one landing zone")
    lz_show.add_argument("code")
    lz_show.set_defaults(handler=handlers_command.cmd_lz_show)

    lz_status = g.add_parser("lz-status", help="change a landing zone status")
    lz_status.add_argument("code")
    lz_status.add_argument("status", choices=vocab.LANDING_ZONE_STATUSES)
    lz_status.set_defaults(handler=handlers_command.cmd_lz_status)

    flight_add = g.add_parser("flight-add", help="request a flight")
    flight_add.add_argument("code")
    flight_add.add_argument("--kind", required=True, choices=vocab.FLIGHT_KINDS)
    flight_add.add_argument("--incident")
    flight_add.add_argument("--priority", default="normal", choices=vocab.OBJECTIVE_PRIORITIES)
    flight_add.add_argument("--patient-count", type=int, default=0)
    flight_add.add_argument("--pickup-lz")
    flight_add.add_argument("--dropoff-lz")
    flight_add.add_argument("--aircraft-weight-kg", type=int)
    flight_add.add_argument("--wind-kph", type=int)
    flight_add.add_argument("--visibility-m", type=int)
    flight_add.add_argument("--ceiling-m", type=int)
    flight_add.add_argument("--notes")
    flight_add.set_defaults(handler=handlers_command.cmd_flight_add)

    flight_list = g.add_parser("flight-list", help="list flight requests")
    flight_list.add_argument("--status", choices=vocab.FLIGHT_STATUSES)
    flight_list.add_argument("--kind", choices=vocab.FLIGHT_KINDS)
    flight_list.set_defaults(handler=handlers_command.cmd_flight_list)

    flight_show = g.add_parser("flight-show", help="show one flight request")
    flight_show.add_argument("code")
    flight_show.set_defaults(handler=handlers_command.cmd_flight_show)

    flight_advance = g.add_parser("flight-advance", help="approve, launch, complete, decline")
    flight_advance.add_argument("code")
    flight_advance.add_argument("status", choices=vocab.FLIGHT_STATUSES)
    flight_advance.add_argument("--reason")
    flight_advance.set_defaults(handler=handlers_command.cmd_flight_advance)

    leg_add = g.add_parser("leg-add", help="record a flight leg")
    leg_add.add_argument("--flight", required=True)
    leg_add.add_argument("--kind", required=True, choices=vocab.FLIGHT_LEG_KINDS)
    leg_add.add_argument("--started-at")
    leg_add.add_argument("--ended-at")
    leg_add.add_argument("--load-kg", type=int)
    leg_add.add_argument("--notes")
    leg_add.set_defaults(handler=handlers_command.cmd_leg_add)

    leg_close = g.add_parser("leg-close", help="close the open flight leg")
    leg_close.add_argument("--flight", required=True)
    leg_close.add_argument("--ended-at")
    leg_close.set_defaults(handler=handlers_command.cmd_leg_close)

    leg_list = g.add_parser("leg-list", help="list flight legs")
    leg_list.add_argument("--flight", required=True)
    leg_list.set_defaults(handler=handlers_command.cmd_leg_list)

    summary = g.add_parser("summary", help="helicopter summary")
    summary.set_defaults(handler=handlers_command.cmd_heli_summary)


def add_permit_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    group = sub.add_parser("permit", help="backcountry permits and trailhead registers")
    g = group.add_subparsers(dest="permit_command", required=True)

    trailhead_add = g.add_parser("trailhead-add", help="add a trailhead register")
    trailhead_add.add_argument("code")
    trailhead_add.add_argument("--name", required=True)
    trailhead_add.add_argument("--zone")
    trailhead_add.add_argument("--capacity-parties", type=int, default=20)
    trailhead_add.add_argument("--notes")
    trailhead_add.set_defaults(handler=handlers_permit.cmd_trailhead_add)

    trailhead_list = g.add_parser("trailhead-list", help="list trailheads")
    trailhead_list.add_argument("--status", choices=vocab.TRAILHEAD_STATUSES)
    trailhead_list.set_defaults(handler=handlers_permit.cmd_trailhead_list)

    trailhead_show = g.add_parser("trailhead-show", help="show one trailhead")
    trailhead_show.add_argument("code")
    trailhead_show.set_defaults(handler=handlers_permit.cmd_trailhead_show)

    trailhead_status = g.add_parser("trailhead-status", help="change a trailhead status")
    trailhead_status.add_argument("code")
    trailhead_status.add_argument("status", choices=vocab.TRAILHEAD_STATUSES)
    trailhead_status.set_defaults(handler=handlers_permit.cmd_trailhead_status)

    issue = g.add_parser("issue", help="issue a backcountry permit")
    issue.add_argument("code")
    issue.add_argument("--trailhead", required=True)
    issue.add_argument("--leader", required=True)
    issue.add_argument("--contact", required=True)
    issue.add_argument("--party-size", type=int, required=True)
    issue.add_argument("--route", required=True)
    issue.add_argument("--starts-on", required=True)
    issue.add_argument("--expected-return-at", required=True)
    issue.add_argument("--vehicle-plate")
    issue.add_argument("--notes")
    issue.set_defaults(handler=handlers_permit.cmd_permit_issue)

    permit_list = g.add_parser("list", help="list permits")
    permit_list.add_argument("--status", choices=vocab.PERMIT_STATUSES)
    permit_list.add_argument("--trailhead")
    permit_list.set_defaults(handler=handlers_permit.cmd_permit_list)

    permit_show = g.add_parser("show", help="show one permit")
    permit_show.add_argument("code")
    permit_show.set_defaults(handler=handlers_permit.cmd_permit_show)

    advance = g.add_parser("advance", help="activate, return, or cancel a permit")
    advance.add_argument("code")
    advance.add_argument("status", choices=vocab.PERMIT_STATUSES)
    advance.add_argument("--members-returned", type=int)
    advance.set_defaults(handler=handlers_permit.cmd_permit_advance)

    partial = g.add_parser("partial-return", help="record some members back")
    partial.add_argument("code")
    partial.add_argument("--members-returned", type=int, required=True)
    partial.set_defaults(handler=handlers_permit.cmd_permit_partial)

    overdue = g.add_parser("overdue", help="parties past expected return")
    overdue.set_defaults(handler=handlers_permit.cmd_permit_overdue)

    mark = g.add_parser("mark-overdue", help="sweep active parties into overdue")
    mark.set_defaults(handler=handlers_permit.cmd_permit_mark_overdue)

    summary = g.add_parser("summary", help="permit summary")
    summary.set_defaults(handler=handlers_permit.cmd_permit_summary)
