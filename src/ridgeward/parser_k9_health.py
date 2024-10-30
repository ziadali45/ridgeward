"""Argument definitions for K9 health commands.

Split from ``parser_k9``: dogs, training, and deployments
stay there, while health checks, injuries, and readiness
declare their arguments on their own.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_k9, vocab_k9


def add_k9_health_commands(g: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    vet_add = g.add_parser("vet-add", help="record a veterinary visit")
    vet_add.add_argument("--dog", required=True)
    vet_add.add_argument("--on-date", required=True)
    vet_add.add_argument("--kind", required=True, choices=vocab_k9.VET_KINDS)
    vet_add.add_argument("--vet-name", required=True)
    vet_add.add_argument("--next-due-on")
    vet_add.add_argument("--cleared", action="store_true", help="clears an earlier injury")
    vet_add.add_argument("--notes")
    vet_add.set_defaults(handler=handlers_k9.cmd_vet_add)

    vet_list = g.add_parser("vet-list", help="veterinary visits with effective due dates")
    vet_list.add_argument("--dog")
    vet_list.add_argument("--kind", choices=vocab_k9.VET_KINDS)
    vet_list.set_defaults(handler=handlers_k9.cmd_vet_list)

    vet_overdue = g.add_parser(
        "vet-overdue", help="dogs past vet due date or never seen; exits 1 when any"
    )
    vet_overdue.add_argument("--as-of")
    vet_overdue.set_defaults(handler=handlers_k9.cmd_vet_overdue)

    weight_add = g.add_parser("weight-add", help="log weight in exact tenths of a kilogram")
    weight_add.add_argument("--dog", required=True)
    weight_add.add_argument("--on-date", required=True)
    weight_add.add_argument("--kg-x10", required=True, type=int)
    weight_add.add_argument("--notes")
    weight_add.set_defaults(handler=handlers_k9.cmd_weight_add)

    weight_list = g.add_parser("weight-list", help="weight history with exact changes")
    weight_list.add_argument("dog_code")
    weight_list.set_defaults(handler=handlers_k9.cmd_weight_list)

    readiness = g.add_parser(
        "readiness",
        help="per-dog readiness with blockers; exits 1 when an operational dog is unready",
    )
    readiness.add_argument("--at")
    readiness.add_argument("--dog", dest="dog_code")
    readiness.add_argument("--rest-hours", type=int, default=vocab_k9.DEFAULT_REST_HOURS)
    readiness.add_argument(
        "--target-minutes", type=int, default=vocab_k9.WEEKLY_TRAINING_TARGET_MINUTES
    )
    readiness.set_defaults(handler=handlers_k9.cmd_readiness)

    summary = g.add_parser("summary", help="K9 team summary; exits 1 while problems remain")
    summary.add_argument("--as-of")
    summary.set_defaults(handler=handlers_k9.cmd_summary)

    workload = g.add_parser("handler-workload", help="dogs and work per handler, busiest first")
    workload.add_argument("--as-of")
    workload.add_argument("--days", type=int, default=90)
    workload.set_defaults(handler=handlers_k9.cmd_handler_workload)
