"""Handlers for teams, dispatch assignments, and mutual aid."""

from __future__ import annotations

import argparse

from ridgeward import (
    care,
    care_handovers,
    care_treatments,
    dispatch,
    dispatch_reports,
    dispatch_response_times,
    dispatch_summary,
    mutual,
    patient_followup_report,
    patients,
    team_members,
    teams,
)
from ridgeward import handlers_common as hc
from ridgeward.config import Settings
from ridgeward.handlers_common import Result, actor
from ridgeward.store import Store

cmd_team_add = hc.write(
    teams.create_team, fields=("code name kind status", ("zone_code", "zone"), hc.NOTES)
)
cmd_team_list = hc.read(teams.list_teams, fields=("status kind",))


cmd_team_show = hc.detail(teams.get_team, ("roster", team_members.team_roster, None))


cmd_team_status = hc.write(teams.set_team_status, positional="code status")
cmd_team_member_add = hc.write(
    team_members.add_team_member,
    fields=(("team_code", "team"), ("member_code", "member"), ("team_role", "role"), "on_date"),
)
cmd_team_member_remove = hc.write(
    team_members.remove_team_member, fields=(("team_code", "team"), ("member_code", "member"))
)
cmd_dispatch_assign = hc.write(
    dispatch.assign_team,
    fields=("code", ("incident_code", "incident"), ("team_code", "team"), "assigned_at", hc.NOTES),
)
cmd_dispatch_list = hc.read(
    dispatch.list_dispatches,
    fields=(("incident_code", "incident"), ("team_code", "team"), "status"),
)
cmd_dispatch_show = hc.read(dispatch.get_dispatch, positional="code")
cmd_dispatch_advance = hc.write(
    dispatch.advance_dispatch, positional="code status", fields=("at", hc.blank("note"))
)
cmd_dispatch_summary = hc.read(dispatch_summary.dispatch_summary)
cmd_dispatch_load = hc.read(dispatch_reports.dispatch_load, fields=("from_at to_at",))
cmd_dispatch_response_times = hc.read(
    dispatch_response_times.response_times,
    fields=("target_minutes from_at to_at",),
    negative=hc.key_negative("breach_count"),
)
cmd_mutual_request = hc.write(
    mutual.request_mutual_aid,
    fields=(
        "code",
        ("incident_code", "incident"),
        "agency kind",
        ("requested_count", "count"),
        "needed_by",
        hc.NOTES,
    ),
)
cmd_mutual_list = hc.read(mutual.list_mutual_aid, fields=(("incident_code", "incident"), "status"))
cmd_mutual_advance = hc.write(
    mutual.advance_mutual_aid, positional="code status", fields=(hc.blank("note"),)
)
cmd_patient_add = hc.write(
    patients.create_patient,
    fields=(
        "code",
        ("incident_code", "incident"),
        "triage age_band",
        hc.blank("complaint"),
        hc.blank("allergies"),
        hc.NOTES,
    ),
)
cmd_patient_list = hc.read(
    patients.list_patients, fields=(("incident_code", "incident"), "status triage")
)


cmd_patient_show = hc.detail(
    patients.get_patient,
    ("assessments", care.list_assessments, None),
    ("treatments", care_treatments.list_treatments, None),
    ("handovers", care_handovers.list_handovers, None),
)


cmd_patient_status = hc.write(
    patients.set_patient_status, positional="code status", fields=("triage",)
)
cmd_patient_summary = hc.read(patients.patient_summary)
cmd_patient_outcomes = hc.read(patients.patient_outcomes, fields=("from_at to_at",))
cmd_patient_followups = hc.read(
    patient_followup_report.patient_followups,
    fields=("as_of stale_after_minutes",),
    negative=hc.key_negative("stale_count"),
)


def cmd_assessment_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    vitals = {
        "breathing_rate": args.breathing_rate,
        "pulse": args.pulse,
        "spo2": args.spo2,
        "systolic_bp": args.systolic_bp,
        "diastolic_bp": args.diastolic_bp,
        "temperature_tenths_c": args.temperature_tenths_c,
        "gcs": args.gcs,
        "pain_score": args.pain_score,
        "glucose_mg_dl": args.glucose_mg_dl,
    }
    result = care.record_assessment(
        store,
        actor(settings),
        patient_code=args.patient,
        kind=args.kind,
        assessed_at=args.assessed_at,
        assessor_member_code=args.assessor,
        notes=args.notes or "",
        **vitals,
    )
    return result, 0


cmd_assessment_list = hc.read(care.list_assessments, positional="patient")
cmd_treatment_add = hc.write(
    care_treatments.record_treatment,
    fields=(
        ("patient_code", "patient"),
        "kind",
        hc.blank("detail"),
        "treated_at",
        ("provider_member_code", "provider"),
    ),
)
cmd_treatment_list = hc.read(care_treatments.list_treatments, positional="patient")
cmd_handover_add = hc.write(
    care_handovers.record_handover,
    fields=(
        ("patient_code", "patient"),
        "destination receiving_party transport_mode handed_over_at",
        hc.blank("summary"),
    ),
)
cmd_handover_list = hc.read(care_handovers.list_handovers, positional="patient")
