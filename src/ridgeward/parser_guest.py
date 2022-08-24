"""Argument definitions for the guest-services group.

Each leaf is one data row in the spec language shared with the
terrain parser: ``--flag!`` required, ``--flag:int`` typed,
``--flag:default:CHOICES`` a default plus a vocab_guest choice
tuple, ``--flag:flag`` a boolean switch, bare tokens positionals.
"""

from __future__ import annotations

import argparse
from typing import Any

from ridgeward import handlers_guest as h
from ridgeward import vocab_guest
from ridgeward.parser_terrain import add_spec_group

_LEAVES: tuple[tuple[str, str, Any, str], ...] = (
    (
        "lost-add",
        "register found property: kind, zone, storage, distinguishing detail",
        h.cmd_lost_add,
        "code --kind!:LOST_KINDS --description! --detail! --zone! --storage! "
        "--found-at --finder --estimated-value-cents:int --retention-days:int --notes",
    ),
    (
        "lost-list",
        "lost property with days stored and disposal eligibility",
        h.cmd_lost_list,
        "--status:LOST_STATUSES --kind:LOST_KINDS --zone --valuable-only:flag --as-of --search",
    ),
    ("lost-show", "one lost item with its claim outcome", h.cmd_lost_show, "code --as-of"),
    (
        "lost-claim",
        "claim an item; the proof must match its distinguishing detail",
        h.cmd_lost_claim,
        "code --claimant! --proof! --at",
    ),
    (
        "lost-return",
        "hand a claimed item back; valuable items need a supervisor note",
        h.cmd_lost_return,
        "code --at --supervisor-note",
    ),
    (
        "lost-dispose",
        "dispose of an unclaimed item once retention has elapsed",
        h.cmd_lost_dispose,
        "code --method!:DISPOSAL_METHODS --on --supervisor-note",
    ),
    (
        "feedback-add",
        "record praise, feedback, or a complaint; SLA deadlines are set",
        h.cmd_feedback_add,
        "code --kind:complaint:FEEDBACK_KINDS --channel!:FEEDBACK_CHANNELS "
        "--category!:FEEDBACK_CATEGORIES --severity:normal:SEVERITIES --guest! "
        "--contact --summary! --received-at --notes",
    ),
    (
        "feedback-list",
        "guest feedback; overdue-only exits 1 while any breach stands",
        h.cmd_feedback_list,
        "--status:FEEDBACK_STATUSES --kind:FEEDBACK_KINDS --category:FEEDBACK_CATEGORIES "
        "--severity:SEVERITIES --channel:FEEDBACK_CHANNELS --overdue-only:flag "
        "--as-of --search",
    ),
    ("feedback-show", "one feedback report with its SLA outcome", h.cmd_feedback_show, "code"),
    (
        "feedback-respond",
        "record the first response against its SLA deadline",
        h.cmd_feedback_respond,
        "code --response! --at",
    ),
    (
        "feedback-escalate",
        "escalate a report one level, at most three, with a reason",
        h.cmd_feedback_escalate,
        "code --reason! --at",
    ),
    (
        "feedback-close",
        "close a report; complaints need a response and a 1-5 score",
        h.cmd_feedback_close,
        "code --at --satisfaction-score:int",
    ),
    (
        "access-add",
        "book an accessibility request; sit-ski links inventory by code",
        h.cmd_access_add,
        "code --guest! --kind!:ACCESS_KINDS --starts-at! --ends-at! --equipment "
        "--companions:int=0 --needs --notes",
    ),
    (
        "access-list",
        "accessibility requests; unassigned-only exits 1 while any wait",
        h.cmd_access_list,
        "--status:ACCESS_STATUSES --kind:ACCESS_KINDS --guide --equipment "
        "--from-on --to-on --unassigned-only:flag --search",
    ),
    (
        "access-show",
        "one accessibility request with guide and inventory",
        h.cmd_access_show,
        "code",
    ),
    (
        "access-assign",
        "assign a guide member; overlapping guide bookings are refused",
        h.cmd_access_assign,
        "code --guide!",
    ),
    (
        "access-advance",
        "confirm, complete, cancel, or no-show an accessibility request",
        h.cmd_access_advance,
        "code status:ACCESS_ADVANCE_STATUSES --at",
    ),
    (
        "group-add",
        "book a group visit: headcount, chaperones, exact-cent bundles",
        h.cmd_group_add,
        "code --kind!:GROUP_KINDS --name! --contact! --visit-on! --headcount!:int "
        "--chaperone-count:int=0 --lunch-per-person-cents:int=0 "
        "--equipment-per-person-cents:int=0 --duration-hours:int=4 --notes",
    ),
    (
        "group-list",
        "group visits with chaperone shortfall and bundle totals",
        h.cmd_group_list,
        "--status:GROUP_STATUSES --kind:GROUP_KINDS --from-on --to-on --search",
    ),
    ("group-show", "one group visit with its pricing", h.cmd_group_show, "code"),
    (
        "group-update",
        "settle a booked group's numbers; totals reprice exactly",
        h.cmd_group_update,
        "code --headcount:int --chaperone-count:int --lunch-per-person-cents:int "
        "--equipment-per-person-cents:int --visit-on --contact --notes",
    ),
    (
        "group-advance",
        "confirm (chaperone ratio met), complete, or cancel a group",
        h.cmd_group_advance,
        "code status:GROUP_ADVANCE_STATUSES --on",
    ),
    (
        "summary",
        "guest-services counts; exits 1 while anything needs attention",
        h.cmd_summary,
        "--as-of",
    ),
    (
        "sla-report",
        "feedback past a response or resolution deadline; exits 1 when any",
        h.cmd_sla_report,
        "--as-of",
    ),
    (
        "retention-report",
        "stored property at or past retention; exits 1 when any",
        h.cmd_retention_report,
        "--as-of",
    ),
    (
        "satisfaction-report",
        "closed-report satisfaction distribution and exact averages",
        h.cmd_satisfaction_report,
        "--from-on --to-on --category:FEEDBACK_CATEGORIES",
    ),
)


def add_guest_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    add_spec_group(
        sub,
        name="guest",
        help_text="lost and found, guest feedback, accessibility, and group visits",
        dest="guest_command",
        leaves=_LEAVES,
        vocab=vocab_guest,
    )
