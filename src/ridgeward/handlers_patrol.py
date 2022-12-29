"""Handlers for members, certifications, zones, and shifts."""

from __future__ import annotations

import argparse

from ridgeward import competency, members, roster, shifts, training, zones
from ridgeward import handlers_common as hc
from ridgeward.config import Settings
from ridgeward.handlers_common import Result
from ridgeward.store import Store

cmd_member_add = hc.write(
    members.create_member,
    fields=("code name role status", hc.blank("phone"), hc.blank("email"), "joined_on", hc.NOTES),
)
cmd_member_list = hc.read(members.list_members, fields=("status role search limit",))


def cmd_member_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    member = members.get_member(store.conn, args.code)
    member["certifications"] = members.list_certifications(store.conn, member_code=args.code)
    return member, 0


cmd_member_update = hc.write(
    members.update_member, positional=("code",), fields=("name role status phone email notes",)
)
cmd_cert_add = hc.write(
    members.add_certification,
    fields=(
        ("member_code", "member"),
        "kind issued_on expires_on",
        hc.blank("issuer"),
        hc.blank("cert_number"),
    ),
)
cmd_cert_list = hc.read(members.list_certifications, fields=(("member_code", "member"),))
cmd_zone_add = hc.write(
    zones.create_zone, fields=("code name kind difficulty status elevation_m", hc.NOTES)
)
cmd_zone_list = hc.read(zones.list_zones, fields=("status kind search",))
cmd_zone_show = hc.read(zones.get_zone, positional=("code",))
cmd_zone_status = hc.write(zones.set_zone_status, positional=("code", "status"))
cmd_shift_add = hc.write(
    shifts.create_shift,
    fields=("code", ("zone_code", "zone"), "starts_at ends_at min_staff", hc.NOTES),
)
cmd_shift_list = hc.read(shifts.list_shifts, fields=(("zone_code", "zone"), "status from_at to_at"))


def cmd_shift_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    shift = shifts.get_shift(store.conn, args.code)
    shift["roster"] = shifts.shift_roster(store.conn, args.code)
    return shift, 0


cmd_shift_status = hc.write(shifts.set_shift_status, positional=("code", "status"))
cmd_shift_assign = hc.write(
    shifts.assign_member,
    fields=(("shift_code", "shift"), ("member_code", "member"), ("assignment_role", "role")),
)
cmd_shift_assignment_status = hc.write(
    shifts.set_assignment_status,
    fields=(("shift_code", "shift"), ("member_code", "member"), "status"),
)
cmd_course_add = hc.write(
    training.create_course,
    fields=("code title certification_kind duration_minutes", hc.blank("provider")),
)
cmd_course_list = hc.read(training.list_courses, fields=("certification_kind",))
cmd_session_add = hc.write(
    training.create_session,
    fields=(
        "code",
        ("course_code", "course"),
        "starts_at ends_at",
        hc.blank("location"),
        ("instructor_member_code", "instructor"),
        "capacity",
    ),
)
cmd_session_list = hc.read(training.list_sessions, fields=(("course_code", "course"),))
cmd_attendance = hc.write(
    training.record_attendance,
    fields=(
        ("session_code", "session"),
        ("member_code", "member"),
        "status",
        ("score_percent", "score"),
    ),
)
cmd_attendance_list = hc.read(
    training.list_attendance, fields=(("session_code", "session"), ("member_code", "member"))
)
cmd_signoff = hc.write(
    competency.record_signoff,
    fields=(
        ("member_code", "member"),
        "certification_kind",
        ("assessor_member_code", "assessor"),
        "result signed_off_on",
        hc.NOTES,
    ),
)
cmd_eligibility = hc.read(
    competency.certification_eligibility, fields=("certification_kind as_of",)
)
cmd_availability_add = hc.write(
    roster.add_availability,
    fields=(("member_code", "member"), "kind starts_at ends_at", hc.blank("reason")),
)
cmd_availability_list = hc.read(roster.list_availability, fields=(("member_code", "member"),))
cmd_availability_remove = hc.write(roster.remove_availability, positional=("block_id",))
cmd_pay_rate_set = hc.write(
    roster.set_pay_rate, fields=(("member_code", "member"), "hourly_rate_cents effective_from")
)
cmd_pay_rate_list = hc.read(roster.list_pay_rates, fields=(("member_code", "member"),))


def cmd_payroll_report(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rows = roster.payroll_summary(store.conn, from_at=args.from_at, to_at=args.to_at)
    missing_rate = any(row["gross_cents"] is None for row in rows)
    return rows, 1 if missing_rate else 0
