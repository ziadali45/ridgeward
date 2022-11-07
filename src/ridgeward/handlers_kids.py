"""Handlers for childcare and kids club commands.

Declared as data through the shared handler factories; only the
composed enrolment detail view stays explicit. Problem reports
answer negative: a summary with unnotified or serious incidents
or an open room without a lead, an attendance report with late
pickups or children still present, a ratio report with a
breached room, a revenue window that refunded anything, an
incident list carrying a serious or unnotified entry, and a
present-only attendance list that found children still in.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_common as hc
from ridgeward import (
    kids_attendance,
    kids_carers,
    kids_enrolments,
    kids_incidents,
    kids_programmes,
    kids_reports,
    kids_rooms,
)
from ridgeward.config import Settings
from ridgeward.store import Store

cmd_room_add = hc.write(
    kids_rooms.create_room,
    fields=("code name", ("zone_code", "zone"), "age_band capacity", hc.NOTES),
)
cmd_room_list = hc.read(
    kids_rooms.list_rooms, fields=(("zone_code", "zone"), "age_band status search")
)
cmd_room_update = hc.write(
    kids_rooms.update_room, positional=("code",), fields=("name capacity notes",)
)
cmd_room_status = hc.write(
    kids_rooms.set_room_status, positional=("code", "status"), fields=("reason on",)
)
cmd_programme_add = hc.write(
    kids_programmes.create_programme,
    fields=(
        "code name kind price_cents min_age_months max_age_months "
        "start_minute end_minute late_fee_cents",
        hc.NOTES,
    ),
)
cmd_programme_list = hc.read(kids_programmes.list_programmes, fields=("kind status search",))
cmd_programme_update = hc.write(
    kids_programmes.update_programme,
    positional=("code",),
    fields=(
        "name price_cents min_age_months max_age_months start_minute "
        "end_minute late_fee_cents status notes",
    ),
)
cmd_enrolment_add = hc.write(
    kids_enrolments.create_enrolment,
    fields=(
        "code",
        ("programme_code", "programme"),
        ("room_code", "room"),
        ("child_name", "child"),
        "birth_date session_date",
        ("guardian_name", "guardian"),
        ("guardian_contact", "guardian_contact", hc.text_or_blank),
        ("allergies", "allergies", hc.text_or_blank),
        ("medical_notes", "medical_notes", hc.text_or_blank),
        hc.NOTES,
    ),
)
cmd_enrolment_list = hc.read(
    kids_enrolments.list_enrolments,
    fields=(("programme_code", "programme"), ("room_code", "room"), "status from_on to_on search"),
)
cmd_enrolment_cancel = hc.write(
    kids_enrolments.cancel_enrolment, positional=("code",), fields=("reason at",)
)
cmd_pickup_add = hc.write(
    kids_enrolments.add_pickup,
    fields=(
        ("enrolment_code", "enrolment"),
        "name relationship",
        ("phone", "phone", hc.text_or_blank),
        hc.NOTES,
    ),
)
cmd_pickup_remove = hc.write(
    kids_enrolments.remove_pickup,
    fields=(("enrolment_code", "enrolment"), "name reason"),
)
cmd_carer_assign = hc.write(
    kids_carers.assign_carer,
    fields=(("room_code", "room"), ("member_code", "member"), "role duty_date at", hc.NOTES),
)
cmd_carer_list = hc.read(
    kids_carers.list_carers,
    fields=(("room_code", "room"), ("member_code", "member"), "role status from_on to_on"),
)
cmd_carer_sign_out = hc.write(
    kids_carers.sign_out_carer,
    fields=(("room_code", "room"), ("member_code", "member"), "duty_date at"),
)
cmd_check_in = hc.write(kids_attendance.check_in, positional=("code",), fields=("at", hc.NOTES))
cmd_check_out = hc.write(
    kids_attendance.check_out,
    positional=("code",),
    fields=(("pickup_name", "pickup"), "at"),
)


def _present_rows(payload: object, args: argparse.Namespace) -> bool:
    return getattr(args, "status", None) == "present" and hc.rows_negative(payload, args)


cmd_attendance_list = hc.read(
    kids_attendance.list_attendance,
    fields=(("room_code", "room"), "status from_on to_on search"),
    negative=_present_rows,
)
cmd_incident_add = hc.write(
    kids_incidents.create_incident,
    fields=(
        "code",
        ("enrolment_code", "enrolment"),
        "kind severity description occurred_at",
        ("action_taken", "action_taken", hc.text_or_blank),
        "parent_notified",
        hc.NOTES,
    ),
)


def _incident_problems(payload: object, _args: argparse.Namespace) -> bool:
    return isinstance(payload, list) and any(
        isinstance(row, dict)
        and (row.get("severity") in ("serious", "critical") or not row.get("parent_notified"))
        for row in payload
    )


cmd_incident_list = hc.read(
    kids_incidents.list_incidents,
    fields=(
        ("enrolment_code", "enrolment"),
        "kind severity unnotified_only from_on to_on",
    ),
    negative=_incident_problems,
)
cmd_incident_notify = hc.write(kids_incidents.notify_parent, positional=("code",), fields=("at",))
cmd_summary = hc.read(
    kids_reports.summary, fields=("as_of",), negative=hc.key_negative("attention")
)
cmd_attendance_report = hc.read(
    kids_reports.attendance,
    fields=("from_on to_on",),
    negative=hc.key_negative("attention"),
)
cmd_ratio_report = hc.read(
    kids_reports.ratio, fields=("as_of",), negative=hc.key_negative("breaches")
)
cmd_revenue = hc.read(
    kids_reports.revenue,
    fields=(("grouping", "by"), "from_on to_on"),
    negative=hc.key_negative("refunds_total"),
)


def cmd_enrolment_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    enrolment = kids_enrolments.get_enrolment(store.conn, args.code)
    enrolment["pickups"] = kids_enrolments.list_pickups(store.conn, args.code)
    enrolment["incidents"] = kids_incidents.list_incidents(store.conn, enrolment_code=args.code)
    attendance = kids_attendance.list_attendance(store.conn, search=args.code)
    enrolment["attendance"] = [
        row for row in attendance if row["enrolment_code"] == enrolment["code"]
    ]
    return enrolment, 0
