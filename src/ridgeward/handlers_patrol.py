"""Handlers for members, certifications, zones, and shifts."""

from __future__ import annotations

import argparse

from ridgeward import members, shifts, zones
from ridgeward.config import Settings
from ridgeward.handlers_common import Result, actor
from ridgeward.store import Store


def cmd_member_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    member = members.create_member(
        store,
        actor(settings),
        code=args.code,
        name=args.name,
        role=args.role,
        status=args.status,
        phone=args.phone or "",
        email=args.email or "",
        joined_on=args.joined_on,
        notes=args.notes or "",
    )
    return member, 0


def cmd_member_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rows = members.list_members(
        store.conn, status=args.status, role=args.role, search=args.search, limit=args.limit
    )
    return rows, 0


def cmd_member_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    member = members.get_member(store.conn, args.code)
    member["certifications"] = members.list_certifications(store.conn, member_code=args.code)
    return member, 0


def cmd_member_update(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    member = members.update_member(
        store,
        actor(settings),
        args.code,
        name=args.name,
        role=args.role,
        status=args.status,
        phone=args.phone,
        email=args.email,
        notes=args.notes,
    )
    return member, 0


def cmd_cert_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    cert = members.add_certification(
        store,
        actor(settings),
        member_code=args.member,
        kind=args.kind,
        issued_on=args.issued_on,
        expires_on=args.expires_on,
        issuer=args.issuer or "",
        cert_number=args.cert_number or "",
    )
    return cert, 0


def cmd_cert_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return members.list_certifications(store.conn, member_code=args.member), 0


def cmd_zone_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    zone = zones.create_zone(
        store,
        actor(settings),
        code=args.code,
        name=args.name,
        kind=args.kind,
        difficulty=args.difficulty,
        status=args.status,
        elevation_m=args.elevation_m,
        notes=args.notes or "",
    )
    return zone, 0


def cmd_zone_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return zones.list_zones(store.conn, status=args.status, kind=args.kind, search=args.search), 0


def cmd_zone_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return zones.get_zone(store.conn, args.code), 0


def cmd_zone_status(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return zones.set_zone_status(store, actor(settings), args.code, args.status), 0


def cmd_shift_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    shift = shifts.create_shift(
        store,
        actor(settings),
        code=args.code,
        zone_code=args.zone,
        starts_at=args.starts_at,
        ends_at=args.ends_at,
        min_staff=args.min_staff,
        notes=args.notes or "",
    )
    return shift, 0


def cmd_shift_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return shifts.list_shifts(
        store.conn,
        zone_code=args.zone,
        status=args.status,
        from_at=args.from_at,
        to_at=args.to_at,
    ), 0


def cmd_shift_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    shift = shifts.get_shift(store.conn, args.code)
    shift["roster"] = shifts.roster(store.conn, args.code)
    return shift, 0


def cmd_shift_status(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return shifts.set_shift_status(store, actor(settings), args.code, args.status), 0


def cmd_shift_assign(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    assignment = shifts.assign_member(
        store,
        actor(settings),
        shift_code=args.shift,
        member_code=args.member,
        assignment_role=args.role,
    )
    return assignment, 0


def cmd_shift_assignment_status(
    store: Store, settings: Settings, args: argparse.Namespace
) -> Result:
    result = shifts.set_assignment_status(
        store,
        actor(settings),
        shift_code=args.shift,
        member_code=args.member,
        status=args.status,
    )
    return result, 0
