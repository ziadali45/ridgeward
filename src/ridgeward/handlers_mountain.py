"""Handlers for avalanche control, materials, lift evacuation, and search."""

from __future__ import annotations

import argparse

from ridgeward import avalanche, evacplans, liftevac, materials
from ridgeward.config import Settings
from ridgeward.handlers_common import Result, actor
from ridgeward.store import Store


def cmd_path_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    path = avalanche.create_path(
        store,
        actor(settings),
        code=args.code,
        zone_code=args.zone,
        name=args.name,
        aspect=args.aspect or "",
        notes=args.notes or "",
    )
    return path, 0


def cmd_path_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return avalanche.list_paths(store.conn, status=args.status, zone_code=args.zone), 0


def cmd_mission_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    mission = avalanche.create_mission(
        store,
        actor(settings),
        code=args.code,
        path_code=args.path,
        lead_member_code=args.lead,
        method=args.method,
        planned_at=args.planned_at,
        notes=args.notes or "",
    )
    return mission, 0


def cmd_mission_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return avalanche.list_missions(store.conn, status=args.status, path_code=args.path), 0


def cmd_mission_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return avalanche.get_mission(store.conn, args.code), 0


def cmd_mission_advance(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    mission = avalanche.advance_mission(
        store,
        actor(settings),
        args.code,
        args.status,
        at=args.at,
        result=args.result,
        crown_depth_cm=args.crown_depth_cm,
        release_width_m=args.release_width_m,
        note=args.note or "",
    )
    return mission, 0


def cmd_material_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    stock = materials.create_stock(
        store,
        actor(settings),
        code=args.code,
        kind=args.kind,
        name=args.name,
        unit=args.unit,
        quantity_on_hand=args.quantity,
        storage_location=args.storage_location or "",
        low_threshold=args.low_threshold,
    )
    return stock, 0


def cmd_material_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rows = materials.list_stock(store.conn, kind=args.kind, low_only=args.low_only)
    return rows, 1 if args.low_only and rows else 0


def cmd_material_move(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    movement = materials.record_movement(
        store,
        actor(settings),
        stock_code=args.stock,
        movement_kind=args.movement,
        quantity=args.quantity,
        mission_code=args.mission,
        moved_at=args.moved_at,
        note=args.note or "",
    )
    return movement, 0


def cmd_material_movements(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return materials.list_movements(store.conn, args.stock, limit=args.limit), 0


def cmd_avalanche_summary(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    summary = avalanche.avalanche_summary(store.conn)
    return summary, 1 if summary["low_stock"] else 0


def cmd_evac_plan_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    plan = evacplans.create_plan(
        store,
        actor(settings),
        code=args.code,
        zone_code=args.zone,
        name=args.name,
        chair_count=args.chairs,
        seats_per_chair=args.seats_per_chair,
        notes=args.notes or "",
    )
    return plan, 0


def cmd_evac_plan_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return evacplans.list_plans(store.conn, status=args.status), 0


def cmd_evac_start(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    event = liftevac.start_event(
        store,
        actor(settings),
        code=args.code,
        plan_code=args.plan,
        lead_member_code=args.lead,
        incident_code=args.incident,
        started_at=args.started_at,
        notes=args.notes or "",
    )
    return event, 0


def cmd_evac_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return liftevac.list_events(store.conn, status=args.status), 0


def cmd_evac_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return liftevac.get_event(store.conn, args.code), 0


def cmd_evac_batch(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    batch = liftevac.record_batch(
        store,
        actor(settings),
        event_code=args.event,
        chair_number=args.chair,
        evacuees=args.evacuees,
        lowered_at=args.lowered_at,
        note=args.note or "",
    )
    return batch, 0


def cmd_evac_advance(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    event = liftevac.advance_event(
        store, actor(settings), args.code, args.status, at=args.at, note=args.note or ""
    )
    return event, 0


def cmd_evac_summary(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return liftevac.evac_summary(store.conn), 0
