"""Handlers for teams, dispatch assignments, and mutual aid."""

from __future__ import annotations

import argparse

from ridgeward import care, dispatch, mutual, patients, teams
from ridgeward import handlers_common as hc
from ridgeward.config import Settings
from ridgeward.handlers_common import Result, actor
from ridgeward.store import Store

cmd_team_add = hc.write(
    teams.create_team, fields=("code name kind status", ("zone_code", "zone"), hc.NOTES)
)
cmd_team_list = hc.read(teams.list_teams, fields=("status kind",))


def cmd_team_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    team = teams.get_team(store.conn, args.code)
    team["roster"] = teams.team_roster(store.conn, args.code)
    return team, 0


cmd_team_status = hc.write(teams.set_team_status, positional=("code", "status"))
cmd_team_member_add = hc.write(
    teams.add_team_member,
    fields=(("team_code", "team"), ("member_code", "member"), ("team_role", "role"), "on_date"),
)
cmd_team_member_remove = hc.write(
    teams.remove_team_member, fields=(("team_code", "team"), ("member_code", "member"))
)
cmd_dispatch_assign = hc.write(
    dispatch.assign_team,
    fields=("code", ("incident_code", "incident"), ("team_code", "team"), "assigned_at", hc.NOTES),
)
cmd_dispatch_list = hc.read(
    dispatch.list_dispatches,
    fields=(("incident_code", "incident"), ("team_code", "team"), "status"),
)
cmd_dispatch_show = hc.read(dispatch.get_dispatch, positional=("code",))
cmd_dispatch_advance = hc.write(
    dispatch.advance_dispatch, positional=("code", "status"), fields=("at", hc.blank("note"))
)
cmd_dispatch_summary = hc.read(dispatch.dispatch_summary)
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
    mutual.advance_mutual_aid, positional=("code", "status"), fields=(hc.blank("note"),)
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


def cmd_patient_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    patient = patients.get_patient(store.conn, args.code)
    patient["assessments"] = care.list_assessments(store.conn, args.code)
    patient["treatments"] = care.list_treatments(store.conn, args.code)
    patient["handovers"] = care.list_handovers(store.conn, args.code)
    return patient, 0


cmd_patient_status = hc.write(
    patients.set_patient_status, positional=("code", "status"), fields=("triage",)
)
cmd_patient_summary = hc.read(patients.patient_summary)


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


cmd_assessment_list = hc.read(care.list_assessments, positional=("patient",))
cmd_treatment_add = hc.write(
    care.record_treatment,
    fields=(
        ("patient_code", "patient"),
        "kind",
        hc.blank("detail"),
        "treated_at",
        ("provider_member_code", "provider"),
    ),
)
cmd_treatment_list = hc.read(care.list_treatments, positional=("patient",))
cmd_handover_add = hc.write(
    care.record_handover,
    fields=(
        ("patient_code", "patient"),
        "destination receiving_party transport_mode handed_over_at",
        hc.blank("summary"),
    ),
)
cmd_handover_list = hc.read(care.list_handovers, positional=("patient",))
