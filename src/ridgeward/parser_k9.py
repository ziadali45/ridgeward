"""Argument definitions for the K9 rescue dog group."""

from __future__ import annotations

import argparse

from ridgeward import handlers_k9, vocab_k9


def add_k9_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    group = sub.add_parser("k9", help="avalanche rescue dogs, training, deployments, health")
    g = group.add_subparsers(dest="k9_command", required=True)

    dog_add = g.add_parser("dog-add", help="register a rescue dog with its handler")
    dog_add.add_argument("code")
    dog_add.add_argument("--name", required=True)
    dog_add.add_argument("--breed", required=True)
    dog_add.add_argument("--born-on", required=True)
    dog_add.add_argument("--sex", required=True, choices=vocab_k9.DOG_SEXES)
    dog_add.add_argument("--handler", required=True, dest="handler_code")
    dog_add.add_argument("--status", default="training", choices=vocab_k9.DOG_STATUSES)
    dog_add.add_argument("--notes")
    dog_add.set_defaults(handler=handlers_k9.cmd_dog_add)

    dog_list = g.add_parser("dog-list", help="dogs by status or handler, with derived age")
    dog_list.add_argument("--status", choices=vocab_k9.DOG_STATUSES)
    dog_list.add_argument("--handler", dest="handler_code")
    dog_list.add_argument("--search")
    dog_list.add_argument("--as-of")
    dog_list.set_defaults(handler=handlers_k9.cmd_dog_list)

    dog_show = g.add_parser("dog-show", help="one dog with certifications and health state")
    dog_show.add_argument("code")
    dog_show.add_argument("--as-of")
    dog_show.set_defaults(handler=handlers_k9.cmd_dog_show)

    dog_status = g.add_parser("dog-status", help="move a dog to a new status")
    dog_status.add_argument("code")
    dog_status.add_argument("status", choices=vocab_k9.DOG_STATUSES)
    dog_status.add_argument("--on-date")
    dog_status.set_defaults(handler=handlers_k9.cmd_dog_status)

    dog_update = g.add_parser("dog-update", help="rename, rebreed, or reassign a dog's handler")
    dog_update.add_argument("code")
    dog_update.add_argument("--name")
    dog_update.add_argument("--breed")
    dog_update.add_argument("--handler", dest="handler_code")
    dog_update.add_argument("--notes")
    dog_update.set_defaults(handler=handlers_k9.cmd_dog_update)

    cert_add = g.add_parser("cert-add", help="record an independently assessed certification")
    cert_add.add_argument("--dog", required=True)
    cert_add.add_argument("--kind", required=True, choices=vocab_k9.CERT_KINDS)
    cert_add.add_argument("--issued-on", required=True)
    cert_add.add_argument("--expires-on", required=True)
    cert_add.add_argument("--assessor", required=True)
    cert_add.add_argument("--notes")
    cert_add.set_defaults(handler=handlers_k9.cmd_cert_add)

    cert_list = g.add_parser("cert-list", help="certifications with derived validity state")
    cert_list.add_argument("--dog")
    cert_list.add_argument("--kind", choices=vocab_k9.CERT_KINDS)
    cert_list.add_argument("--as-of")
    cert_list.set_defaults(handler=handlers_k9.cmd_cert_list)

    cert_expiring = g.add_parser(
        "cert-expiring", help="expired or soon-expiring certifications; exits 1 when any"
    )
    cert_expiring.add_argument("--as-of")
    cert_expiring.add_argument("--within-days", type=int, default=vocab_k9.CERT_EXPIRY_WARNING_DAYS)
    cert_expiring.set_defaults(handler=handlers_k9.cmd_cert_expiring)
    _add_activity_commands(g)
    _add_health_commands(g)


def _add_activity_commands(g: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    training_add = g.add_parser("training-add", help="log a training session")
    training_add.add_argument("--dog", required=True)
    training_add.add_argument("--handler", required=True, dest="handler_code")
    training_add.add_argument("--on-date", required=True)
    training_add.add_argument("--kind", required=True, choices=vocab_k9.TRAINING_KINDS)
    training_add.add_argument("--duration-minutes", required=True, type=int)
    training_add.add_argument("--result", required=True, choices=vocab_k9.TRAINING_RESULTS)
    training_add.add_argument("--notes")
    training_add.set_defaults(handler=handlers_k9.cmd_training_add)

    training_list = g.add_parser("training-list", help="training sessions in a window")
    training_list.add_argument("--dog")
    training_list.add_argument("--handler", dest="handler_code")
    training_list.add_argument("--kind", choices=vocab_k9.TRAINING_KINDS)
    training_list.add_argument("--from-on")
    training_list.add_argument("--to-on")
    training_list.set_defaults(handler=handlers_k9.cmd_training_list)

    weekly = g.add_parser(
        "training-weekly", help="weekly minutes per dog vs target; exits 1 when any below"
    )
    weekly.add_argument("--as-of")
    weekly.add_argument("--week-start")
    weekly.add_argument(
        "--target-minutes", type=int, default=vocab_k9.WEEKLY_TRAINING_TARGET_MINUTES
    )
    weekly.set_defaults(handler=handlers_k9.cmd_training_weekly)

    deploy_add = g.add_parser("deploy-add", help="deploy an operational dog to an open incident")
    deploy_add.add_argument("code")
    deploy_add.add_argument("--dog", required=True)
    deploy_add.add_argument("--incident", required=True)
    deploy_add.add_argument("--deployed-at", required=True)
    deploy_add.add_argument("--handler", dest="handler_code")
    deploy_add.add_argument("--substitute-reason")
    deploy_add.add_argument("--returned-at")
    deploy_add.add_argument("--outcome", choices=vocab_k9.DEPLOYMENT_OUTCOMES)
    deploy_add.add_argument("--area-searched-m2", type=int, default=0)
    deploy_add.add_argument("--notes")
    deploy_add.set_defaults(handler=handlers_k9.cmd_deploy_add)

    deploy_close = g.add_parser("deploy-close", help="record a deployed dog's return")
    deploy_close.add_argument("code")
    deploy_close.add_argument("--returned-at", required=True)
    deploy_close.add_argument("--outcome", required=True, choices=vocab_k9.DEPLOYMENT_OUTCOMES)
    deploy_close.add_argument("--area-searched-m2", type=int, default=0)
    deploy_close.set_defaults(handler=handlers_k9.cmd_deploy_close)

    deploy_list = g.add_parser("deploy-list", help="deployments by dog, incident, or outcome")
    deploy_list.add_argument("--dog")
    deploy_list.add_argument("--incident")
    deploy_list.add_argument("--handler", dest="handler_code")
    deploy_list.add_argument("--outcome", choices=vocab_k9.DEPLOYMENT_OUTCOMES)
    deploy_list.add_argument("--open-only", action="store_true")
    deploy_list.set_defaults(handler=handlers_k9.cmd_deploy_list)

    deploy_show = g.add_parser("deploy-show", help="one deployment by code")
    deploy_show.add_argument("code")
    deploy_show.set_defaults(handler=handlers_k9.cmd_deploy_show)

    deploy_stats = g.add_parser("deploy-stats", help="outcome counts, deployed time, area")
    deploy_stats.add_argument("--from-on")
    deploy_stats.add_argument("--to-on")
    deploy_stats.set_defaults(handler=handlers_k9.cmd_deploy_stats)


def _add_health_commands(g: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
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
