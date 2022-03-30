"""Argument definitions for command, helicopter, and permit groups."""

from __future__ import annotations

import argparse

from ridgeward import handlers_command, vocab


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
