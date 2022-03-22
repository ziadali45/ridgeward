"""Argument definitions for volunteer and safety command groups."""

from __future__ import annotations

import argparse

from ridgeward import handlers_people, vocab


def add_volunteer_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    volunteer = sub.add_parser("volunteer", help="volunteer patrol program")
    v_sub = volunteer.add_subparsers(dest="volunteer_command", required=True)

    add = v_sub.add_parser("add", help="register a volunteer applicant")
    add.add_argument("code")
    add.add_argument("--name", required=True)
    add.add_argument("--email")
    add.add_argument("--phone")
    add.add_argument("--joined-on")
    add.add_argument("--orientation-on")
    add.add_argument("--waiver-on")
    add.add_argument("--emergency-contact")
    add.add_argument("--notes")
    add.set_defaults(handler=handlers_people.cmd_volunteer_add)

    update = v_sub.add_parser("update", help="record onboarding milestones")
    update.add_argument("code")
    update.add_argument("--orientation-on")
    update.add_argument("--waiver-on")
    update.add_argument("--emergency-contact")
    update.set_defaults(handler=handlers_people.cmd_volunteer_update)

    status = v_sub.add_parser("status", help="change a volunteer status")
    status.add_argument("code")
    status.add_argument("status", choices=vocab.VOLUNTEER_STATUSES)
    status.set_defaults(handler=handlers_people.cmd_volunteer_status)

    listing = v_sub.add_parser("list", help="list volunteers")
    listing.add_argument("--status", choices=vocab.VOLUNTEER_STATUSES)
    listing.set_defaults(handler=handlers_people.cmd_volunteer_list)

    hours_log = v_sub.add_parser("hours-log", help="log volunteer hours")
    hours_log.add_argument("--volunteer", required=True)
    hours_log.add_argument("--worked-on", required=True)
    hours_log.add_argument("--minutes", type=int, required=True)
    hours_log.add_argument("--activity", required=True, choices=vocab.VOLUNTEER_ACTIVITIES)
    hours_log.add_argument("--zone")
    hours_log.add_argument("--notes")
    hours_log.set_defaults(handler=handlers_people.cmd_volunteer_hours_log)

    hours_list = v_sub.add_parser("hours-list", help="list volunteer hours")
    hours_list.add_argument("--volunteer")
    hours_list.add_argument("--activity", choices=vocab.VOLUNTEER_ACTIVITIES)
    hours_list.set_defaults(handler=handlers_people.cmd_volunteer_hours_list)

    summary = v_sub.add_parser("summary", help="volunteer program summary")
    summary.set_defaults(handler=handlers_people.cmd_volunteer_summary)


def add_safety_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    safety = sub.add_parser("safety", help="safety campaigns and signage")
    s_sub = safety.add_subparsers(dest="safety_command", required=True)

    campaign_add = s_sub.add_parser("campaign-add", help="add a safety campaign")
    campaign_add.add_argument("code")
    campaign_add.add_argument("--name", required=True)
    campaign_add.add_argument("--theme", required=True, choices=vocab.CAMPAIGN_THEMES)
    campaign_add.add_argument("--starts-on", required=True)
    campaign_add.add_argument("--ends-on", required=True)
    campaign_add.add_argument("--status", default="planned", choices=vocab.CAMPAIGN_STATUSES)
    campaign_add.add_argument("--audience")
    campaign_add.add_argument("--notes")
    campaign_add.set_defaults(handler=handlers_people.cmd_campaign_add)

    campaign_list = s_sub.add_parser("campaign-list", help="list safety campaigns")
    campaign_list.add_argument("--status", choices=vocab.CAMPAIGN_STATUSES)
    campaign_list.add_argument("--theme", choices=vocab.CAMPAIGN_THEMES)
    campaign_list.set_defaults(handler=handlers_people.cmd_campaign_list)

    campaign_status = s_sub.add_parser("campaign-status", help="change a campaign status")
    campaign_status.add_argument("code")
    campaign_status.add_argument("status", choices=vocab.CAMPAIGN_STATUSES)
    campaign_status.set_defaults(handler=handlers_people.cmd_campaign_status)

    sign_add = s_sub.add_parser("sign-add", help="install a sign")
    sign_add.add_argument("code")
    sign_add.add_argument("--zone", required=True)
    sign_add.add_argument("--kind", required=True, choices=vocab.SIGN_KINDS)
    sign_add.add_argument("--message", required=True)
    sign_add.add_argument("--campaign")
    sign_add.add_argument("--installed-on")
    sign_add.add_argument("--interval-days", type=int, default=90)
    sign_add.add_argument("--notes")
    sign_add.set_defaults(handler=handlers_people.cmd_sign_add)

    sign_list = s_sub.add_parser("sign-list", help="list signs")
    sign_list.add_argument("--zone")
    sign_list.add_argument("--status", choices=vocab.SIGN_STATUSES)
    sign_list.add_argument("--kind", choices=vocab.SIGN_KINDS)
    sign_list.set_defaults(handler=handlers_people.cmd_sign_list)

    sign_show = s_sub.add_parser("sign-show", help="show a sign with inspections")
    sign_show.add_argument("code")
    sign_show.set_defaults(handler=handlers_people.cmd_sign_show)

    inspect = s_sub.add_parser("sign-inspect", help="record a sign inspection")
    inspect.add_argument("--sign", required=True)
    inspect.add_argument("--condition", required=True, choices=vocab.SIGN_CONDITIONS)
    inspect.add_argument("--action", default="none", choices=vocab.INSPECTION_ACTIONS)
    inspect.add_argument("--inspector")
    inspect.add_argument("--inspected-on")
    inspect.add_argument("--interval-days", type=int, default=90)
    inspect.add_argument("--notes")
    inspect.set_defaults(handler=handlers_people.cmd_sign_inspect)

    inspections = s_sub.add_parser("sign-inspections", help="list sign inspections")
    inspections.add_argument("--sign", required=True)
    inspections.set_defaults(handler=handlers_people.cmd_sign_inspections)

    overdue = s_sub.add_parser("sign-overdue", help="signs overdue for inspection")
    overdue.set_defaults(handler=handlers_people.cmd_sign_overdue)

    summary = s_sub.add_parser("summary", help="safety summary")
    summary.set_defaults(handler=handlers_people.cmd_safety_summary)
