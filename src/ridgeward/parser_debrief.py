"""Argument definitions for the incident debrief group."""

from __future__ import annotations

import argparse

from ridgeward import handlers_debrief, vocab, vocab_debrief


def add_debrief_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    group = sub.add_parser("debrief", help="incident debriefs, lessons learned, follow-up actions")
    g = group.add_subparsers(dest="debrief_command", required=True)

    add = g.add_parser("add", help="schedule a debrief of a resolved incident")
    add.add_argument("code")
    add.add_argument("--incident", required=True)
    add.add_argument("--facilitator", required=True)
    add.add_argument("--scheduled-at", required=True)
    add.set_defaults(handler=handlers_debrief.cmd_debrief_add)

    listing = g.add_parser("list", help="list debriefs, optionally only overdue")
    listing.add_argument("--status", choices=vocab_debrief.DEBRIEF_STATUSES)
    listing.add_argument("--incident")
    listing.add_argument("--facilitator")
    listing.add_argument("--overdue-only", action="store_true")
    listing.add_argument("--as-of")
    listing.set_defaults(handler=handlers_debrief.cmd_debrief_list)

    show = g.add_parser("show", help="one debrief with attendees, lessons, actions")
    show.add_argument("code")
    show.set_defaults(handler=handlers_debrief.cmd_debrief_show)

    hold = g.add_parser("hold", help="mark a scheduled debrief as held")
    hold.add_argument("code")
    hold.add_argument("--held-at")
    hold.add_argument("--summary")
    hold.set_defaults(handler=handlers_debrief.cmd_debrief_hold)

    close = g.add_parser("close", help="close a held debrief through its gate")
    close.add_argument("code")
    close.add_argument("--summary")
    close.add_argument("--no-lessons", help="explicit statement that there were no lessons")
    close.set_defaults(handler=handlers_debrief.cmd_debrief_close)

    cancel = g.add_parser("cancel", help="cancel a scheduled debrief with a reason")
    cancel.add_argument("code")
    cancel.add_argument("--reason", required=True)
    cancel.set_defaults(handler=handlers_debrief.cmd_debrief_cancel)

    attendee_add = g.add_parser("attendee-add", help="seat a member at a debrief")
    attendee_add.add_argument("--debrief", required=True)
    attendee_add.add_argument("--member", required=True)
    attendee_add.add_argument("--role", required=True, choices=vocab_debrief.ATTENDEE_ROLES)
    attendee_add.add_argument("--attended", action="store_true")
    attendee_add.set_defaults(handler=handlers_debrief.cmd_attendee_add)

    attendee_list = g.add_parser("attendee-list", help="attendees of one debrief")
    attendee_list.add_argument("--debrief", required=True)
    attendee_list.set_defaults(handler=handlers_debrief.cmd_attendee_list)

    attendee_mark = g.add_parser("attendee-mark", help="mark an attendee present or absent")
    attendee_mark.add_argument("--debrief", required=True)
    attendee_mark.add_argument("--member", required=True)
    attendee_mark.add_argument("--attended", action=argparse.BooleanOptionalAction, required=True)
    attendee_mark.set_defaults(handler=handlers_debrief.cmd_attendee_mark)

    lesson_add = g.add_parser("lesson-add", help="record a lesson while held")
    lesson_add.add_argument("--debrief", required=True)
    lesson_add.add_argument("--category", required=True, choices=vocab_debrief.LESSON_CATEGORIES)
    lesson_add.add_argument("--severity", required=True, choices=vocab_debrief.LESSON_SEVERITIES)
    lesson_add.add_argument("--text", required=True)
    lesson_add.add_argument("--recorded-by", required=True)
    lesson_add.set_defaults(handler=handlers_debrief.cmd_lesson_add)

    lesson_list = g.add_parser("lesson-list", help="lessons by category or severity")
    lesson_list.add_argument("--debrief")
    lesson_list.add_argument("--category", choices=vocab_debrief.LESSON_CATEGORIES)
    lesson_list.add_argument("--severity", choices=vocab_debrief.LESSON_SEVERITIES)
    lesson_list.add_argument("--incident-severity", choices=vocab.INCIDENT_SEVERITIES)
    lesson_list.add_argument("--search")
    lesson_list.set_defaults(handler=handlers_debrief.cmd_lesson_list)

    lesson_summary = g.add_parser("lesson-summary", help="lesson counts by category")
    lesson_summary.add_argument("--debrief")
    lesson_summary.set_defaults(handler=handlers_debrief.cmd_lesson_summary)

    action_add = g.add_parser("action-add", help="create an owned follow-up action")
    action_add.add_argument("code")
    action_add.add_argument("--debrief", required=True)
    action_add.add_argument("--title", required=True)
    action_add.add_argument("--owner", required=True)
    action_add.add_argument("--due-on", required=True)
    action_add.add_argument("--priority", default="normal", choices=vocab_debrief.ACTION_PRIORITIES)
    action_add.add_argument("--lesson-id", type=int)
    action_add.set_defaults(handler=handlers_debrief.cmd_action_add)

    action_list = g.add_parser("action-list", help="follow-up actions, optionally overdue")
    action_list.add_argument("--status", choices=vocab_debrief.ACTION_STATUSES)
    action_list.add_argument("--owner")
    action_list.add_argument("--debrief")
    action_list.add_argument("--priority", choices=vocab_debrief.ACTION_PRIORITIES)
    action_list.add_argument("--overdue-only", action="store_true")
    action_list.add_argument("--as-of")
    action_list.set_defaults(handler=handlers_debrief.cmd_action_list)

    action_advance = g.add_parser("action-advance", help="move an action to a new status")
    action_advance.add_argument("code")
    action_advance.add_argument("status", choices=vocab_debrief.ACTION_STATUSES)
    action_advance.add_argument("--evidence")
    action_advance.add_argument("--reason")
    action_advance.add_argument("--completed-on")
    action_advance.set_defaults(handler=handlers_debrief.cmd_action_advance)

    action_overdue = g.add_parser("action-overdue", help="overdue and blocked actions")
    action_overdue.add_argument("--as-of")
    action_overdue.set_defaults(handler=handlers_debrief.cmd_action_overdue)

    workload = g.add_parser("owner-workload", help="open actions per owner")
    workload.add_argument("--as-of")
    workload.set_defaults(handler=handlers_debrief.cmd_owner_workload)

    review_add = g.add_parser("review-add", help="review an action's progress")
    review_add.add_argument("--action", required=True)
    review_add.add_argument("--reviewer", required=True)
    review_add.add_argument("--verdict", required=True, choices=vocab_debrief.REVIEW_VERDICTS)
    review_add.add_argument("--note")
    review_add.add_argument("--reviewed-at")
    review_add.set_defaults(handler=handlers_debrief.cmd_review_add)

    review_list = g.add_parser("review-list", help="review history of one action")
    review_list.add_argument("--action", required=True)
    review_list.set_defaults(handler=handlers_debrief.cmd_review_list)

    stale = g.add_parser("stale", help="open actions with no recent review")
    stale.add_argument("--as-of")
    stale.set_defaults(handler=handlers_debrief.cmd_stale)

    summary = g.add_parser("summary", help="debrief programme summary")
    summary.add_argument("--as-of")
    summary.set_defaults(handler=handlers_debrief.cmd_summary)

    coverage = g.add_parser("coverage", help="resolved incidents without a closed debrief")
    coverage.add_argument("--from-on")
    coverage.add_argument("--to-on")
    coverage.set_defaults(handler=handlers_debrief.cmd_coverage)

    load = g.add_parser("facilitator-load", help="debriefs carried per facilitator")
    load.set_defaults(handler=handlers_debrief.cmd_facilitator_load)

    ageing = g.add_parser("action-ageing", help="action ageing by priority")
    ageing.add_argument("--as-of")
    ageing.set_defaults(handler=handlers_debrief.cmd_action_ageing)

    linkage = g.add_parser("lesson-linkage", help="lessons with follow-up actions")
    linkage.set_defaults(handler=handlers_debrief.cmd_lesson_linkage)
