"""Argument definitions for teams, dispatch, and mutual aid.

Patient and clinical-care groups live in ``parser_patient``.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_response, vocab


def add_team_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    team = sub.add_parser("team", help="response teams and rosters")
    team_sub = team.add_subparsers(dest="team_command", required=True)

    add = team_sub.add_parser("add", help="add a response team")
    add.add_argument("code")
    add.add_argument("--name", required=True)
    add.add_argument("--kind", required=True, choices=vocab.TEAM_KINDS)
    add.add_argument("--status", default="standby", choices=vocab.TEAM_STATUSES)
    add.add_argument("--zone")
    add.add_argument("--notes")
    add.set_defaults(handler=handlers_response.cmd_team_add)

    listing = team_sub.add_parser("list", help="list teams")
    listing.add_argument("--status", choices=vocab.TEAM_STATUSES)
    listing.add_argument("--kind", choices=vocab.TEAM_KINDS)
    listing.set_defaults(handler=handlers_response.cmd_team_list)

    show = team_sub.add_parser("show", help="show one team with its roster")
    show.add_argument("code")
    show.set_defaults(handler=handlers_response.cmd_team_show)

    status = team_sub.add_parser("status", help="change a team status")
    status.add_argument("code")
    status.add_argument("status", choices=vocab.TEAM_STATUSES)
    status.set_defaults(handler=handlers_response.cmd_team_status)

    member_add = team_sub.add_parser("member-add", help="add a member to a team")
    member_add.add_argument("team")
    member_add.add_argument("member")
    member_add.add_argument("--role", required=True, choices=vocab.TEAM_MEMBER_ROLES)
    member_add.add_argument("--on-date")
    member_add.set_defaults(handler=handlers_response.cmd_team_member_add)

    member_remove = team_sub.add_parser("member-remove", help="remove a member from a team")
    member_remove.add_argument("team")
    member_remove.add_argument("member")
    member_remove.set_defaults(handler=handlers_response.cmd_team_member_remove)


def add_dispatch_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    dispatch = sub.add_parser("dispatch", help="team dispatch to incidents")
    dispatch_sub = dispatch.add_subparsers(dest="dispatch_command", required=True)

    assign = dispatch_sub.add_parser("assign", help="dispatch a team to an incident")
    assign.add_argument("code")
    assign.add_argument("--incident", required=True)
    assign.add_argument("--team", required=True)
    assign.add_argument("--assigned-at")
    assign.add_argument("--notes")
    assign.set_defaults(handler=handlers_response.cmd_dispatch_assign)

    listing = dispatch_sub.add_parser("list", help="list dispatch assignments")
    listing.add_argument("--incident")
    listing.add_argument("--team")
    listing.add_argument("--status", choices=vocab.DISPATCH_STATUSES)
    listing.set_defaults(handler=handlers_response.cmd_dispatch_list)

    show = dispatch_sub.add_parser("show", help="show one dispatch assignment")
    show.add_argument("code")
    show.set_defaults(handler=handlers_response.cmd_dispatch_show)

    advance = dispatch_sub.add_parser("advance", help="move a dispatch to a new status")
    advance.add_argument("code")
    advance.add_argument("status", choices=vocab.DISPATCH_STATUSES)
    advance.add_argument("--at")
    advance.add_argument("--note")
    advance.set_defaults(handler=handlers_response.cmd_dispatch_advance)

    summary = dispatch_sub.add_parser("summary", help="dispatch and mutual-aid summary")
    summary.set_defaults(handler=handlers_response.cmd_dispatch_summary)

    load = dispatch_sub.add_parser("load", help="per-team dispatch load and idle teams")
    load.add_argument("--from", dest="from_at")
    load.add_argument("--to", dest="to_at")
    load.set_defaults(handler=handlers_response.cmd_dispatch_load)

    response = dispatch_sub.add_parser("response-times", help="response vs target")
    response.add_argument("--target-minutes", type=int, default=20)
    response.add_argument("--from", dest="from_at")
    response.add_argument("--to", dest="to_at")
    response.set_defaults(handler=handlers_response.cmd_dispatch_response_times)


def add_mutual_aid_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    mutual = sub.add_parser("mutual-aid", help="mutual aid requests")
    mutual_sub = mutual.add_subparsers(dest="mutual_aid_command", required=True)

    request = mutual_sub.add_parser("request", help="request mutual aid for an incident")
    request.add_argument("code")
    request.add_argument("--incident", required=True)
    request.add_argument("--agency", required=True)
    request.add_argument("--kind", required=True, choices=vocab.MUTUAL_AID_KINDS)
    request.add_argument("--count", type=int, default=1)
    request.add_argument("--needed-by")
    request.add_argument("--notes")
    request.set_defaults(handler=handlers_response.cmd_mutual_request)

    listing = mutual_sub.add_parser("list", help="list mutual aid requests")
    listing.add_argument("--incident")
    listing.add_argument("--status", choices=vocab.MUTUAL_AID_STATUSES)
    listing.set_defaults(handler=handlers_response.cmd_mutual_list)

    advance = mutual_sub.add_parser("advance", help="move a mutual aid request")
    advance.add_argument("code")
    advance.add_argument("status", choices=vocab.MUTUAL_AID_STATUSES)
    advance.add_argument("--note")
    advance.set_defaults(handler=handlers_response.cmd_mutual_advance)
