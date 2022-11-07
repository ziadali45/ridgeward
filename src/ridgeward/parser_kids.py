"""Argument definitions for the kids club group.

Each leaf is one data row in the spec language shared with the
terrain parser: ``--flag!`` required, ``--flag:int`` typed,
``--flag:default:CHOICES`` a default plus a vocab_kids choice
tuple, ``--flag:flag`` a boolean switch, bare tokens positionals.
"""

from __future__ import annotations

import argparse
from typing import Any

from ridgeward import handlers_kids as h
from ridgeward import vocab_kids
from ridgeward.parser_terrain import add_spec_group

_LEAVES: tuple[tuple[str, str, Any, str], ...] = (
    (
        "room-add",
        "register a room in a zone for one age band, capacity capped",
        h.cmd_room_add,
        "code --name! --zone! --age-band!:AGE_BAND_NAMES --capacity!:int --notes",
    ),
    (
        "room-list",
        "rooms with present children and live enrolment counts",
        h.cmd_room_list,
        "--zone --age-band:AGE_BAND_NAMES --status:ROOM_STATUSES --search",
    ),
    (
        "room-update",
        "rename or resize a room inside its band ceiling",
        h.cmd_room_update,
        "code --name --capacity:int --notes",
    ),
    (
        "room-status",
        "open earned by ratio cover, close, or maintenance with reason",
        h.cmd_room_status,
        "code status:ROOM_STATUSES --reason --on",
    ),
    (
        "programme-add",
        "register a half or full day: price, age months, window, late fee",
        h.cmd_programme_add,
        "code --name! --kind!:PROGRAMME_KINDS --price-cents!:int "
        "--min-age-months!:int --max-age-months!:int --start-minute!:int "
        "--end-minute!:int --late-fee-cents:int=0 --notes",
    ),
    (
        "programme-list",
        "programmes with enrolment and net revenue counts",
        h.cmd_programme_list,
        "--kind:PROGRAMME_KINDS --status:PROGRAMME_STATUSES --search",
    ),
    (
        "programme-update",
        "reprice, retime, or retire a programme; kind is identity",
        h.cmd_programme_update,
        "code --name --price-cents:int --min-age-months:int "
        "--max-age-months:int --start-minute:int --end-minute:int "
        "--late-fee-cents:int --status:PROGRAMME_STATUSES --notes",
    ),
    (
        "enrolment-add",
        "enrol a child: exact age months, seat, sibling discount exact",
        h.cmd_enrolment_add,
        "code --programme! --room! --child! --birth-date! --session-date! "
        "--guardian! --guardian-contact --allergies --medical-notes --notes",
    ),
    (
        "enrolment-list",
        "enrolments with exact money, pickups, and attendance state",
        h.cmd_enrolment_list,
        "--programme --room --status:ENROLMENT_STATUSES --from-on --to-on --search",
    ),
    (
        "enrolment-show",
        "one enrolment with pickups, attendance, and incidents",
        h.cmd_enrolment_show,
        "code",
    ),
    (
        "enrolment-cancel",
        "cancel on the exact day tier, reason required",
        h.cmd_enrolment_cancel,
        "code --reason --at",
    ),
    (
        "pickup-add",
        "authorise one more person to collect a child",
        h.cmd_pickup_add,
        "--enrolment! --name! --relationship:other:PICKUP_RELATIONSHIPS --phone --notes",
    ),
    (
        "pickup-remove",
        "withdraw a pickup's authority at once, reason required",
        h.cmd_pickup_remove,
        "--enrolment! --name! --reason",
    ),
    (
        "carer-assign",
        "sign a qualified member in to a room for a duty day",
        h.cmd_carer_assign,
        "--room! --member! --role:assistant:CARER_ROLES --duty-date --at --notes",
    ),
    (
        "carer-list",
        "carer duty rows with required certifications",
        h.cmd_carer_list,
        "--room --member --role:CARER_ROLES --status:CARER_STATUSES --from-on --to-on",
    ),
    (
        "carer-sign-out",
        "sign a carer out unless children still need their cover",
        h.cmd_carer_sign_out,
        "--room! --member! --duty-date --at",
    ),
    (
        "check-in",
        "check a child in to an open, ratio-covered room",
        h.cmd_check_in,
        "code --at --notes",
    ),
    (
        "check-out",
        "release a child only to an authorised pickup; late fee exact",
        h.cmd_check_out,
        "code --pickup! --at",
    ),
    (
        "attendance-list",
        "attendance rows; present-only listing exits 1 while any in",
        h.cmd_attendance_list,
        "--room --status:ATTENDANCE_STATUSES --from-on --to-on --search",
    ),
    (
        "incident-add",
        "log an incident or illness against an enrolment",
        h.cmd_incident_add,
        "code --enrolment! --kind!:INCIDENT_KINDS "
        "--severity!:INCIDENT_SEVERITIES --description! --occurred-at "
        "--action-taken --parent-notified:flag --notes",
    ),
    (
        "incident-list",
        "incident log; exits 1 on serious or unnotified entries",
        h.cmd_incident_list,
        "--enrolment --kind:INCIDENT_KINDS --severity:INCIDENT_SEVERITIES "
        "--unnotified-only:flag --from-on --to-on",
    ),
    (
        "incident-notify",
        "mark the parent told about an incident",
        h.cmd_incident_notify,
        "code --at",
    ),
    (
        "summary",
        "club day counts, revenue, incidents; exits 1 on problems",
        h.cmd_summary,
        "--as-of",
    ),
    (
        "attendance-report",
        "per-day arrivals, collections, lateness; exits 1 on problems",
        h.cmd_attendance_report,
        "--from-on --to-on",
    ),
    (
        "ratio-report",
        "per-room ratio cover for a day; exits 1 on breaches",
        h.cmd_ratio_report,
        "--as-of",
    ),
    (
        "revenue",
        "enrolment revenue by programme, kind, room, or day; exits 1",
        h.cmd_revenue,
        "--by:programme:REVENUE_GROUPINGS --from-on --to-on",
    ),
)


def add_kids_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    add_spec_group(
        sub,
        name="kids",
        help_text="childcare and kids club: rooms, programmes, enrolments, care, reports",
        dest="kids_command",
        leaves=_LEAVES,
        vocab=vocab_kids,
    )
