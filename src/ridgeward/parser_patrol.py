"""Argument definitions for members, certifications, zones, and shifts."""

from __future__ import annotations

import argparse

from ridgeward import handlers_patrol, vocab


def add_member_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    member = sub.add_parser("member", help="patrol members and certifications")
    member_sub = member.add_subparsers(dest="member_command", required=True)

    add = member_sub.add_parser("add", help="add a member")
    add.add_argument("code")
    add.add_argument("--name", required=True)
    add.add_argument("--role", required=True, choices=vocab.MEMBER_ROLES)
    add.add_argument("--status", default="active", choices=vocab.MEMBER_STATUSES)
    add.add_argument("--phone")
    add.add_argument("--email")
    add.add_argument("--joined-on")
    add.add_argument("--notes")
    add.set_defaults(handler=handlers_patrol.cmd_member_add)

    listing = member_sub.add_parser("list", help="list members")
    listing.add_argument("--status", choices=vocab.MEMBER_STATUSES)
    listing.add_argument("--role", choices=vocab.MEMBER_ROLES)
    listing.add_argument("--search")
    listing.add_argument("--limit", type=int, default=200)
    listing.set_defaults(handler=handlers_patrol.cmd_member_list)

    show = member_sub.add_parser("show", help="show one member with certifications")
    show.add_argument("code")
    show.set_defaults(handler=handlers_patrol.cmd_member_show)

    update = member_sub.add_parser("update", help="update member fields")
    update.add_argument("code")
    update.add_argument("--name")
    update.add_argument("--role", choices=vocab.MEMBER_ROLES)
    update.add_argument("--status", choices=vocab.MEMBER_STATUSES)
    update.add_argument("--phone")
    update.add_argument("--email")
    update.add_argument("--notes")
    update.set_defaults(handler=handlers_patrol.cmd_member_update)

    cert = sub.add_parser("cert", help="member certifications")
    cert_sub = cert.add_subparsers(dest="cert_command", required=True)
    cert_add = cert_sub.add_parser("add", help="record a certification")
    cert_add.add_argument("--member", required=True)
    cert_add.add_argument("--kind", required=True, choices=vocab.CERTIFICATION_KINDS)
    cert_add.add_argument("--issued-on", required=True)
    cert_add.add_argument("--expires-on", required=True)
    cert_add.add_argument("--issuer")
    cert_add.add_argument("--cert-number")
    cert_add.set_defaults(handler=handlers_patrol.cmd_cert_add)

    cert_list = cert_sub.add_parser("list", help="list certifications")
    cert_list.add_argument("--member")
    cert_list.set_defaults(handler=handlers_patrol.cmd_cert_list)


def add_zone_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    zone = sub.add_parser("zone", help="trails, lifts, and patrolled areas")
    zone_sub = zone.add_subparsers(dest="zone_command", required=True)

    add = zone_sub.add_parser("add", help="add a zone")
    add.add_argument("code")
    add.add_argument("--name", required=True)
    add.add_argument("--kind", required=True, choices=vocab.ZONE_KINDS)
    add.add_argument("--difficulty", default="unrated", choices=vocab.ZONE_DIFFICULTIES)
    add.add_argument("--status", default="open", choices=vocab.ZONE_STATUSES)
    add.add_argument("--elevation-m", type=int)
    add.add_argument("--notes")
    add.set_defaults(handler=handlers_patrol.cmd_zone_add)

    listing = zone_sub.add_parser("list", help="list zones")
    listing.add_argument("--status", choices=vocab.ZONE_STATUSES)
    listing.add_argument("--kind", choices=vocab.ZONE_KINDS)
    listing.add_argument("--search")
    listing.set_defaults(handler=handlers_patrol.cmd_zone_list)

    show = zone_sub.add_parser("show", help="show one zone")
    show.add_argument("code")
    show.set_defaults(handler=handlers_patrol.cmd_zone_show)

    status = zone_sub.add_parser("status", help="change a zone status")
    status.add_argument("code")
    status.add_argument("status", choices=vocab.ZONE_STATUSES)
    status.set_defaults(handler=handlers_patrol.cmd_zone_status)


def add_shift_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    shift = sub.add_parser("shift", help="patrol shifts and assignments")
    shift_sub = shift.add_subparsers(dest="shift_command", required=True)

    add = shift_sub.add_parser("add", help="add a shift")
    add.add_argument("code")
    add.add_argument("--zone", required=True)
    add.add_argument("--starts-at", required=True)
    add.add_argument("--ends-at", required=True)
    add.add_argument("--min-staff", type=int, default=2)
    add.add_argument("--notes")
    add.set_defaults(handler=handlers_patrol.cmd_shift_add)

    listing = shift_sub.add_parser("list", help="list shifts")
    listing.add_argument("--zone")
    listing.add_argument("--status", choices=vocab.SHIFT_STATUSES)
    listing.add_argument("--from", dest="from_at")
    listing.add_argument("--to", dest="to_at")
    listing.set_defaults(handler=handlers_patrol.cmd_shift_list)

    show = shift_sub.add_parser("show", help="show one shift with its roster")
    show.add_argument("code")
    show.set_defaults(handler=handlers_patrol.cmd_shift_show)

    status = shift_sub.add_parser("status", help="change a shift status")
    status.add_argument("code")
    status.add_argument("status", choices=vocab.SHIFT_STATUSES)
    status.set_defaults(handler=handlers_patrol.cmd_shift_status)

    assign = shift_sub.add_parser("assign", help="assign a member to a shift")
    assign.add_argument("shift")
    assign.add_argument("member")
    assign.add_argument("--role", required=True, choices=vocab.ASSIGNMENT_ROLES)
    assign.set_defaults(handler=handlers_patrol.cmd_shift_assign)

    assignment = shift_sub.add_parser("assignment-status", help="change an assignment status")
    assignment.add_argument("shift")
    assignment.add_argument("member")
    assignment.add_argument("status", choices=vocab.ASSIGNMENT_STATUSES)
    assignment.set_defaults(handler=handlers_patrol.cmd_shift_assignment_status)


def add_training_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    training = sub.add_parser("training", help="courses, attendance, and sign-offs")
    training_sub = training.add_subparsers(dest="training_command", required=True)

    course_add = training_sub.add_parser("course-add", help="add a training course")
    course_add.add_argument("code")
    course_add.add_argument("--title", required=True)
    course_add.add_argument(
        "--certification-kind", required=True, choices=vocab.CERTIFICATION_KINDS
    )
    course_add.add_argument("--duration-minutes", type=int, required=True)
    course_add.add_argument("--provider")
    course_add.set_defaults(handler=handlers_patrol.cmd_course_add)

    course_list = training_sub.add_parser("course-list", help="list courses")
    course_list.add_argument("--certification-kind", choices=vocab.CERTIFICATION_KINDS)
    course_list.set_defaults(handler=handlers_patrol.cmd_course_list)

    session_add = training_sub.add_parser("session-add", help="schedule a course session")
    session_add.add_argument("code")
    session_add.add_argument("--course", required=True)
    session_add.add_argument("--starts-at", required=True)
    session_add.add_argument("--ends-at", required=True)
    session_add.add_argument("--location")
    session_add.add_argument("--instructor")
    session_add.add_argument("--capacity", type=int, default=20)
    session_add.set_defaults(handler=handlers_patrol.cmd_session_add)

    session_list = training_sub.add_parser("session-list", help="list course sessions")
    session_list.add_argument("--course")
    session_list.set_defaults(handler=handlers_patrol.cmd_session_list)

    attendance = training_sub.add_parser("attendance", help="record session attendance")
    attendance.add_argument("session")
    attendance.add_argument("member")
    attendance.add_argument("--status", default="registered", choices=vocab.ATTENDANCE_STATUSES)
    attendance.add_argument("--score", type=int)
    attendance.set_defaults(handler=handlers_patrol.cmd_attendance)

    attendance_list = training_sub.add_parser("attendance-list", help="list attendance")
    attendance_list.add_argument("--session")
    attendance_list.add_argument("--member")
    attendance_list.set_defaults(handler=handlers_patrol.cmd_attendance_list)

    signoff = training_sub.add_parser("signoff", help="record a competency sign-off")
    signoff.add_argument("member")
    signoff.add_argument("--certification-kind", required=True, choices=vocab.CERTIFICATION_KINDS)
    signoff.add_argument("--assessor", required=True)
    signoff.add_argument("--result", required=True, choices=vocab.SIGNOFF_RESULTS)
    signoff.add_argument("--signed-off-on")
    signoff.add_argument("--notes")
    signoff.set_defaults(handler=handlers_patrol.cmd_signoff)

    eligibility = training_sub.add_parser("eligibility", help="members eligible for certification")
    eligibility.add_argument("--certification-kind", choices=vocab.CERTIFICATION_KINDS)
    eligibility.add_argument("--as-of")
    eligibility.set_defaults(handler=handlers_patrol.cmd_eligibility)


def add_roster_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    availability = sub.add_parser("availability", help="member availability blocks")
    availability_sub = availability.add_subparsers(dest="availability_command", required=True)
    block_add = availability_sub.add_parser("add", help="add an availability block")
    block_add.add_argument("member")
    block_add.add_argument("--kind", required=True, choices=vocab.AVAILABILITY_KINDS)
    block_add.add_argument("--starts-at", required=True)
    block_add.add_argument("--ends-at", required=True)
    block_add.add_argument("--reason")
    block_add.set_defaults(handler=handlers_patrol.cmd_availability_add)

    block_list = availability_sub.add_parser("list", help="list availability blocks")
    block_list.add_argument("--member")
    block_list.set_defaults(handler=handlers_patrol.cmd_availability_list)

    block_remove = availability_sub.add_parser("remove", help="remove a block by id")
    block_remove.add_argument("block_id", type=int)
    block_remove.set_defaults(handler=handlers_patrol.cmd_availability_remove)

    payroll = sub.add_parser("payroll", help="pay rates and payroll summaries")
    payroll_sub = payroll.add_subparsers(dest="payroll_command", required=True)
    rate_set = payroll_sub.add_parser("rate-set", help="set a member hourly rate")
    rate_set.add_argument("member")
    rate_set.add_argument("--hourly-rate-cents", type=int, required=True)
    rate_set.add_argument("--effective-from", required=True)
    rate_set.set_defaults(handler=handlers_patrol.cmd_pay_rate_set)

    rate_list = payroll_sub.add_parser("rate-list", help="list pay rates")
    rate_list.add_argument("--member")
    rate_list.set_defaults(handler=handlers_patrol.cmd_pay_rate_list)

    report = payroll_sub.add_parser("report", help="gross pay in a window")
    report.add_argument("--from", dest="from_at", required=True)
    report.add_argument("--to", dest="to_at", required=True)
    report.set_defaults(handler=handlers_patrol.cmd_payroll_report)
