"""Argument definitions for the operational report group.

Split from ``parser_ops``: incidents, equipment, and
conditions stay there, while coverage, certification,
incident, equipment, workload, zone, and briefing reports
declare their arguments on their own.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_ops


def add_report_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    report = sub.add_parser("report", help="operational reports")
    report_sub = report.add_subparsers(dest="report_command", required=True)

    coverage = report_sub.add_parser("coverage", help="shifts below minimum staffing")
    coverage.add_argument("--from", dest="from_at", required=True)
    coverage.add_argument("--to", dest="to_at", required=True)
    coverage.set_defaults(handler=handlers_ops.cmd_report_coverage)

    certs = report_sub.add_parser("certs", help="certifications expiring soon")
    certs.add_argument("--within-days", type=int, default=30)
    certs.add_argument("--as-of")
    certs.set_defaults(handler=handlers_ops.cmd_report_certs)

    expired = report_sub.add_parser("expired-certs", help="lapsed certifications")
    expired.add_argument("--as-of")
    expired.set_defaults(handler=handlers_ops.cmd_report_expired_certs)

    incidents = report_sub.add_parser("incidents", help="incident statistics")
    incidents.add_argument("--from", dest="from_at")
    incidents.add_argument("--to", dest="to_at")
    incidents.set_defaults(handler=handlers_ops.cmd_report_incidents)

    equipment = report_sub.add_parser("equipment", help="equipment checks due")
    equipment.add_argument("--within-days", type=int, default=14)
    equipment.add_argument("--as-of")
    equipment.set_defaults(handler=handlers_ops.cmd_report_equipment)

    workload = report_sub.add_parser("workload", help="member hours in a window")
    workload.add_argument("--from", dest="from_at", required=True)
    workload.add_argument("--to", dest="to_at", required=True)
    workload.set_defaults(handler=handlers_ops.cmd_report_workload)

    zones = report_sub.add_parser("zones", help="zone counts by status")
    zones.set_defaults(handler=handlers_ops.cmd_report_zones)

    briefing = report_sub.add_parser("briefing", help="morning attention list across all areas")
    briefing.add_argument("--on-date")
    briefing.set_defaults(handler=handlers_ops.cmd_report_briefing)
