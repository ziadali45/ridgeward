"""Handlers for teams, dispatch assignments, and mutual aid."""

from __future__ import annotations

import argparse

from ridgeward import care, dispatch, mutual, patients, teams
from ridgeward.config import Settings
from ridgeward.handlers_common import Result, actor
from ridgeward.store import Store


def cmd_team_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    team = teams.create_team(
        store,
        actor(settings),
        code=args.code,
        name=args.name,
        kind=args.kind,
        status=args.status,
        zone_code=args.zone,
        notes=args.notes or "",
    )
    return team, 0


def cmd_team_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return teams.list_teams(store.conn, status=args.status, kind=args.kind), 0


def cmd_team_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    team = teams.get_team(store.conn, args.code)
    team["roster"] = teams.team_roster(store.conn, args.code)
    return team, 0


def cmd_team_status(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return teams.set_team_status(store, actor(settings), args.code, args.status), 0


def cmd_team_member_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    result = teams.add_team_member(
        store,
        actor(settings),
        team_code=args.team,
        member_code=args.member,
        team_role=args.role,
        on_date=args.on_date,
    )
    return result, 0


def cmd_team_member_remove(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    result = teams.remove_team_member(
        store, actor(settings), team_code=args.team, member_code=args.member
    )
    return result, 0


def cmd_dispatch_assign(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    result = dispatch.assign_team(
        store,
        actor(settings),
        code=args.code,
        incident_code=args.incident,
        team_code=args.team,
        assigned_at=args.assigned_at,
        notes=args.notes or "",
    )
    return result, 0


def cmd_dispatch_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rows = dispatch.list_dispatches(
        store.conn, incident_code=args.incident, team_code=args.team, status=args.status
    )
    return rows, 0


def cmd_dispatch_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return dispatch.get_dispatch(store.conn, args.code), 0


def cmd_dispatch_advance(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    result = dispatch.advance_dispatch(
        store, actor(settings), args.code, args.status, at=args.at, note=args.note or ""
    )
    return result, 0


def cmd_dispatch_summary(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return dispatch.dispatch_summary(store.conn), 0


def cmd_mutual_request(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    result = mutual.request_mutual_aid(
        store,
        actor(settings),
        code=args.code,
        incident_code=args.incident,
        agency=args.agency,
        kind=args.kind,
        requested_count=args.count,
        needed_by=args.needed_by,
        notes=args.notes or "",
    )
    return result, 0


def cmd_mutual_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return mutual.list_mutual_aid(store.conn, incident_code=args.incident, status=args.status), 0


def cmd_mutual_advance(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    result = mutual.advance_mutual_aid(
        store, actor(settings), args.code, args.status, note=args.note or ""
    )
    return result, 0


def cmd_patient_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    patient = patients.create_patient(
        store,
        actor(settings),
        code=args.code,
        incident_code=args.incident,
        triage=args.triage,
        age_band=args.age_band,
        complaint=args.complaint or "",
        allergies=args.allergies or "",
        notes=args.notes or "",
    )
    return patient, 0


def cmd_patient_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rows = patients.list_patients(
        store.conn, incident_code=args.incident, status=args.status, triage=args.triage
    )
    return rows, 0


def cmd_patient_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    patient = patients.get_patient(store.conn, args.code)
    patient["assessments"] = care.list_assessments(store.conn, args.code)
    patient["treatments"] = care.list_treatments(store.conn, args.code)
    patient["handovers"] = care.list_handovers(store.conn, args.code)
    return patient, 0


def cmd_patient_status(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    result = patients.set_patient_status(
        store, actor(settings), args.code, args.status, triage=args.triage
    )
    return result, 0


def cmd_patient_summary(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return patients.patient_summary(store.conn), 0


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


def cmd_assessment_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return care.list_assessments(store.conn, args.patient), 0


def cmd_treatment_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    result = care.record_treatment(
        store,
        actor(settings),
        patient_code=args.patient,
        kind=args.kind,
        detail=args.detail or "",
        treated_at=args.treated_at,
        provider_member_code=args.provider,
    )
    return result, 0


def cmd_treatment_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return care.list_treatments(store.conn, args.patient), 0


def cmd_handover_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    result = care.record_handover(
        store,
        actor(settings),
        patient_code=args.patient,
        destination=args.destination,
        receiving_party=args.receiving_party,
        transport_mode=args.transport_mode,
        handed_over_at=args.handed_over_at,
        summary=args.summary or "",
    )
    return result, 0


def cmd_handover_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return care.list_handovers(store.conn, args.patient), 0
