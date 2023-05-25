"""Argument definitions for teams, dispatch, and mutual aid."""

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


def add_patient_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    patient = sub.add_parser("patient", help="patients and triage")
    patient_sub = patient.add_subparsers(dest="patient_command", required=True)

    add = patient_sub.add_parser("add", help="add a patient to an incident")
    add.add_argument("code")
    add.add_argument("--incident", required=True)
    add.add_argument("--triage", required=True, choices=vocab.TRIAGE_CATEGORIES)
    add.add_argument("--age-band", default="unknown", choices=vocab.AGE_BANDS)
    add.add_argument("--complaint")
    add.add_argument("--allergies")
    add.add_argument("--notes")
    add.set_defaults(handler=handlers_response.cmd_patient_add)

    listing = patient_sub.add_parser("list", help="list patients")
    listing.add_argument("--incident")
    listing.add_argument("--status", choices=vocab.PATIENT_STATUSES)
    listing.add_argument("--triage", choices=vocab.TRIAGE_CATEGORIES)
    listing.set_defaults(handler=handlers_response.cmd_patient_list)

    show = patient_sub.add_parser("show", help="show one patient with care records")
    show.add_argument("code")
    show.set_defaults(handler=handlers_response.cmd_patient_show)

    status = patient_sub.add_parser("status", help="change patient status or triage")
    status.add_argument("code")
    status.add_argument("status", choices=vocab.PATIENT_STATUSES)
    status.add_argument("--triage", choices=vocab.TRIAGE_CATEGORIES)
    status.set_defaults(handler=handlers_response.cmd_patient_status)

    summary = patient_sub.add_parser("summary", help="patient and care summary")
    summary.set_defaults(handler=handlers_response.cmd_patient_summary)

    outcomes = patient_sub.add_parser("outcomes", help="triage-by-status outcome matrix")
    outcomes.add_argument("--from", dest="from_at")
    outcomes.add_argument("--to", dest="to_at")
    outcomes.set_defaults(handler=handlers_response.cmd_patient_outcomes)

    followups = patient_sub.add_parser("follow-ups", help="open patients gone quiet")
    followups.add_argument("--as-of")
    followups.add_argument("--stale-after-minutes", type=int, default=120)
    followups.set_defaults(handler=handlers_response.cmd_patient_followups)

    assessment = sub.add_parser("assessment", help="patient assessments and vitals")
    assessment_sub = assessment.add_subparsers(dest="assessment_command", required=True)
    assess_add = assessment_sub.add_parser("add", help="record an assessment")
    assess_add.add_argument("patient")
    assess_add.add_argument("--kind", default="primary", choices=vocab.ASSESSMENT_KINDS)
    assess_add.add_argument("--assessed-at")
    assess_add.add_argument("--assessor")
    assess_add.add_argument("--notes")
    for field in vocab.VITAL_RANGES:
        assess_add.add_argument(f"--{field.replace('_', '-')}", type=int)
    assess_add.set_defaults(handler=handlers_response.cmd_assessment_add)
    assess_list = assessment_sub.add_parser("list", help="list a patient's assessments")
    assess_list.add_argument("patient")
    assess_list.set_defaults(handler=handlers_response.cmd_assessment_list)

    treatment = sub.add_parser("treatment", help="patient treatments")
    treatment_sub = treatment.add_subparsers(dest="treatment_command", required=True)
    treat_add = treatment_sub.add_parser("add", help="record a treatment")
    treat_add.add_argument("patient")
    treat_add.add_argument("--kind", required=True, choices=vocab.TREATMENT_KINDS)
    treat_add.add_argument("--detail")
    treat_add.add_argument("--treated-at")
    treat_add.add_argument("--provider")
    treat_add.set_defaults(handler=handlers_response.cmd_treatment_add)
    treat_list = treatment_sub.add_parser("list", help="list a patient's treatments")
    treat_list.add_argument("patient")
    treat_list.set_defaults(handler=handlers_response.cmd_treatment_list)

    handover = sub.add_parser("handover", help="patient handovers")
    handover_sub = handover.add_subparsers(dest="handover_command", required=True)
    hand_add = handover_sub.add_parser("add", help="hand a patient over")
    hand_add.add_argument("patient")
    hand_add.add_argument("--destination", required=True, choices=vocab.HANDOVER_DESTINATIONS)
    hand_add.add_argument("--receiving-party", required=True)
    hand_add.add_argument("--transport-mode", required=True, choices=vocab.TRANSPORT_MODES)
    hand_add.add_argument("--handed-over-at")
    hand_add.add_argument("--summary")
    hand_add.set_defaults(handler=handlers_response.cmd_handover_add)
    hand_list = handover_sub.add_parser("list", help="list a patient's handovers")
    hand_list.add_argument("patient")
    hand_list.set_defaults(handler=handlers_response.cmd_handover_list)
