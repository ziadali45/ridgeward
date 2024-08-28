"""Argument definitions for training courses and the roster.

Split from ``parser_patrol``, which keeps member, zone, and
shift commands. Training proves a member may work a role;
the roster then publishes who actually works, so the two
flag groups sit together apart from the patrol registers.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_patrol, vocab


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
