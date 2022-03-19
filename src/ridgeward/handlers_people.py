"""Handlers for volunteers and safety campaigns/signage."""

from __future__ import annotations

import argparse

from ridgeward import safety, volunteers
from ridgeward.config import Settings
from ridgeward.handlers_common import Result, actor
from ridgeward.store import Store


def cmd_volunteer_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    volunteer = volunteers.create_volunteer(
        store,
        actor(settings),
        code=args.code,
        name=args.name,
        email=args.email or "",
        phone=args.phone or "",
        joined_on=args.joined_on,
        orientation_on=args.orientation_on,
        waiver_on=args.waiver_on,
        emergency_contact=args.emergency_contact or "",
        notes=args.notes or "",
    )
    return volunteer, 0


def cmd_volunteer_update(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    volunteer = volunteers.update_onboarding(
        store,
        actor(settings),
        args.code,
        orientation_on=args.orientation_on,
        waiver_on=args.waiver_on,
        emergency_contact=args.emergency_contact,
    )
    return volunteer, 0


def cmd_volunteer_status(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return volunteers.set_volunteer_status(store, actor(settings), args.code, args.status), 0


def cmd_volunteer_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return volunteers.list_volunteers(store.conn, status=args.status), 0


def cmd_volunteer_hours_log(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    entry = volunteers.log_hours(
        store,
        actor(settings),
        volunteer_code=args.volunteer,
        worked_on=args.worked_on,
        minutes=args.minutes,
        activity=args.activity,
        zone_code=args.zone,
        notes=args.notes or "",
    )
    return entry, 0


def cmd_volunteer_hours_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return volunteers.list_hours(
        store.conn, volunteer_code=args.volunteer, activity=args.activity
    ), 0


def cmd_volunteer_summary(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return volunteers.volunteer_summary(store.conn), 0


def cmd_campaign_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    campaign = safety.create_campaign(
        store,
        actor(settings),
        code=args.code,
        name=args.name,
        theme=args.theme,
        starts_on=args.starts_on,
        ends_on=args.ends_on,
        status=args.status,
        audience=args.audience or "",
        notes=args.notes or "",
    )
    return campaign, 0


def cmd_campaign_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return safety.list_campaigns(store.conn, status=args.status, theme=args.theme), 0


def cmd_campaign_status(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return safety.set_campaign_status(store, actor(settings), args.code, args.status), 0


def cmd_sign_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    sign = safety.create_sign(
        store,
        actor(settings),
        code=args.code,
        zone_code=args.zone,
        kind=args.kind,
        message=args.message,
        campaign_code=args.campaign,
        installed_on=args.installed_on,
        inspection_interval_days=args.interval_days,
        notes=args.notes or "",
    )
    return sign, 0


def cmd_sign_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return safety.list_signs(store.conn, zone_code=args.zone, status=args.status, kind=args.kind), 0


def cmd_sign_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    sign = safety.get_sign(store.conn, args.code)
    sign["inspections"] = safety.list_inspections(store.conn, args.code)
    return sign, 1 if sign["status"] == "needs_repair" else 0


def cmd_sign_inspect(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    inspection = safety.inspect_sign(
        store,
        actor(settings),
        sign_code=args.sign,
        condition=args.condition,
        action=args.action,
        inspector_code=args.inspector,
        inspected_on=args.inspected_on,
        interval_days=args.interval_days,
        notes=args.notes or "",
    )
    return inspection, 1 if inspection["sign_status"] == "needs_repair" else 0


def cmd_sign_inspections(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return safety.list_inspections(store.conn, args.sign), 0


def cmd_sign_overdue(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    overdue = safety.overdue_signs(store.conn)
    return overdue, 1 if overdue else 0


def cmd_safety_summary(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    summary = safety.safety_summary(store.conn)
    return summary, 1 if summary["overdue_inspections"] or summary["needs_repair"] else 0
