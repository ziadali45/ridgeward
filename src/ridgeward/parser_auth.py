"""Argument definitions for actor credentials.

Secrets are never arguments: bootstrap and rotation read
``RIDGEWARD_ACTOR_SECRET`` / ``RIDGEWARD_ACTOR_SECRET_NEW`` from the
environment or prompt on a TTY, so they stay out of argv, shell
history, and logs.
"""

from __future__ import annotations

import argparse

from ridgeward import auth, handlers_auth


def add_auth_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    parser = sub.add_parser("auth", help="actor credentials and authorization")
    auth_sub = parser.add_subparsers(dest="auth_command", required=True)

    bootstrap = auth_sub.add_parser(
        "bootstrap", help="create the first admin credential (secret from environment)"
    )
    bootstrap.set_defaults(handler=handlers_auth.cmd_bootstrap)

    add = auth_sub.add_parser("add", help="admin adds an actor credential")
    add.add_argument("actor_name")
    add.add_argument("--role", required=True, choices=auth.ROLES)
    add.set_defaults(handler=handlers_auth.cmd_add)

    listing = auth_sub.add_parser("list", help="list actor credentials (never secrets)")
    listing.set_defaults(handler=handlers_auth.cmd_list)

    disable = auth_sub.add_parser("disable", help="admin disables a credential")
    disable.add_argument("actor_name")
    disable.set_defaults(handler=handlers_auth.cmd_disable)

    enable = auth_sub.add_parser("enable", help="admin enables a credential")
    enable.add_argument("actor_name")
    enable.set_defaults(handler=handlers_auth.cmd_enable)

    rotate = auth_sub.add_parser("rotate", help="rotate a secret (new secret from environment)")
    rotate.add_argument("actor_name")
    rotate.set_defaults(handler=handlers_auth.cmd_rotate)

    whoami = auth_sub.add_parser("whoami", help="show the authenticated actor and role")
    whoami.set_defaults(handler=handlers_auth.cmd_whoami)
