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
