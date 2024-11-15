"""Argument definitions for the K9 rescue dog group."""

from __future__ import annotations

import argparse

from ridgeward import handlers_k9 as h
from ridgeward import vocab_k9
from ridgeward.parser_k9_health import add_k9_health_commands
from ridgeward.parser_spec import Leaf, add_spec_leaves

_LEAVES: tuple[Leaf, ...] = (
    (
        "dog-add",
        "register a rescue dog with its handler",
        h.cmd_dog_add,
        "code --name! --breed! --born-on! --sex!:DOG_SEXES "
        "--handler>handler_code! --status:training:DOG_STATUSES --notes",
    ),
    (
        "dog-list",
        "dogs by status or handler, with derived age",
        h.cmd_dog_list,
        "--status:DOG_STATUSES --handler>handler_code --search --as-of",
    ),
    ("dog-show", "one dog with certifications and health state", h.cmd_dog_show, "code --as-of"),
    (
        "dog-status",
        "move a dog to a new status",
        h.cmd_dog_status,
        "code status:DOG_STATUSES --on-date",
    ),
    (
        "dog-update",
        "rename, rebreed, or reassign a dog's handler",
        h.cmd_dog_update,
        "code --name --breed --handler>handler_code --notes",
    ),
    (
        "cert-add",
        "record an independently assessed certification",
        h.cmd_cert_add,
        "--dog! --kind!:CERT_KINDS --issued-on! --expires-on! --assessor! --notes",
    ),
    (
        "cert-list",
        "certifications with derived validity state",
        h.cmd_cert_list,
        "--dog --kind:CERT_KINDS --as-of",
    ),
    (
        "cert-expiring",
        "expired or soon-expiring certifications; exits 1 when any",
        h.cmd_cert_expiring,
        "--as-of --within-days:int=@CERT_EXPIRY_WARNING_DAYS",
    ),
    (
        "training-add",
        "log a training session",
        h.cmd_training_add,
        "--dog! --handler>handler_code! --on-date! --kind!:TRAINING_KINDS "
        "--duration-minutes!:int --result!:TRAINING_RESULTS --notes",
    ),
    (
        "training-list",
        "training sessions in a window",
        h.cmd_training_list,
        "--dog --handler>handler_code --kind:TRAINING_KINDS --from-on --to-on",
    ),
    (
        "training-weekly",
        "weekly minutes per dog vs target; exits 1 when any below",
        h.cmd_training_weekly,
        "--as-of --week-start --target-minutes:int=@WEEKLY_TRAINING_TARGET_MINUTES",
    ),
    (
        "deploy-add",
        "deploy an operational dog to an open incident",
        h.cmd_deploy_add,
        "code --dog! --incident! --deployed-at! --handler>handler_code "
        "--substitute-reason --returned-at --outcome:DEPLOYMENT_OUTCOMES "
        "--area-searched-m2:int=0 --notes",
    ),
    (
        "deploy-close",
        "record a deployed dog's return",
        h.cmd_deploy_close,
        "code --returned-at! --outcome!:DEPLOYMENT_OUTCOMES --area-searched-m2:int=0",
    ),
    (
        "deploy-list",
        "deployments by dog, incident, or outcome",
        h.cmd_deploy_list,
        "--dog --incident --handler>handler_code --outcome:DEPLOYMENT_OUTCOMES --open-only:flag",
    ),
    ("deploy-show", "one deployment by code", h.cmd_deploy_show, "code"),
    (
        "deploy-stats",
        "outcome counts, deployed time, area",
        h.cmd_deploy_stats,
        "--from-on --to-on",
    ),
)


def add_k9_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    group = sub.add_parser("k9", help="avalanche rescue dogs, training, deployments, health")
    g = group.add_subparsers(dest="k9_command", required=True)
    add_spec_leaves(g, _LEAVES, vocab_k9)
    add_k9_health_commands(g)
