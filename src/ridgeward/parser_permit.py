"""Argument definitions for the backcountry permit group.

Split from ``parser_command``: trailhead registers and permit
issue, advance, partial return, and overdue commands. Command
posts and helicopter groups stay in ``parser_command``.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_permit, vocab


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
