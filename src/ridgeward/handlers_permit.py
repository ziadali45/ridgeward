"""Handlers for backcountry permits and trailhead registers."""

from __future__ import annotations

import argparse

from ridgeward import permits, trailheads
from ridgeward.config import Settings
from ridgeward.handlers_common import Result, actor
from ridgeward.store import Store


def cmd_trailhead_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    trailhead = trailheads.create_trailhead(
        store,
        actor(settings),
        code=args.code,
        name=args.name,
        zone_code=args.zone,
        capacity_parties=args.capacity_parties,
        notes=args.notes or "",
    )
    return trailhead, 0


def cmd_trailhead_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return trailheads.list_trailheads(store.conn, status=args.status), 0


def cmd_trailhead_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return trailheads.get_trailhead(store.conn, args.code), 0


def cmd_trailhead_status(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return trailheads.set_trailhead_status(store, actor(settings), args.code, args.status), 0


def cmd_permit_issue(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    permit = permits.issue_permit(
        store,
        actor(settings),
        code=args.code,
        trailhead_code=args.trailhead,
        leader_name=args.leader,
        contact=args.contact,
        party_size=args.party_size,
        route=args.route,
        starts_on=args.starts_on,
        expected_return_at=args.expected_return_at,
        vehicle_plate=args.vehicle_plate or "",
        notes=args.notes or "",
    )
    return permit, 0


def cmd_permit_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rows = permits.list_permits(store.conn, status=args.status, trailhead_code=args.trailhead)
    return rows, 0


def cmd_permit_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return permits.get_permit(store.conn, args.code), 0


def cmd_permit_advance(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    permit = permits.advance_permit(
        store,
        actor(settings),
        code=args.code,
        status=args.status,
        members_returned=args.members_returned,
    )
    return permit, 0


def cmd_permit_partial(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    permit = permits.record_partial_return(
        store, actor(settings), code=args.code, members_returned=args.members_returned
    )
    return permit, 1


def cmd_permit_overdue(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rows = permits.overdue_permits(store.conn)
    return rows, 1 if rows else 0


def cmd_permit_mark_overdue(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    result = permits.mark_overdue(store, actor(settings))
    return result, 1 if result["count"] else 0


def cmd_permit_summary(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    summary = permits.permit_summary(store.conn)
    overdue = summary["overdue_permits"]
    return summary, 1 if isinstance(overdue, list) and overdue else 0
