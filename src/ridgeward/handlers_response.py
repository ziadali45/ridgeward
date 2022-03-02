"""Handlers for teams, dispatch assignments, and mutual aid."""

from __future__ import annotations

import argparse

from ridgeward import dispatch, mutual, teams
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
