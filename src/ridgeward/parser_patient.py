"""Argument definitions for patients, assessments, treatments, handovers.

Clinical care of one patient lives apart from the team, dispatch,
and mutual-aid groups so each parser module names one workflow.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_response, vocab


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
