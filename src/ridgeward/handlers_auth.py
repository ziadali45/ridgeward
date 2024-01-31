"""Handlers for actor credentials.

Secrets arrive through the environment or a TTY prompt only; these
handlers pass them straight to the auth domain and never render,
log, or audit them.
"""

from __future__ import annotations

import argparse

from ridgeward import auth, auth_verify
from ridgeward.config import Settings
from ridgeward.errors import ValidationError
from ridgeward.handlers_common import Result, actor
from ridgeward.store import Store


def cmd_bootstrap(store: Store, settings: Settings, _args: argparse.Namespace) -> Result:
    return auth.bootstrap(store, actor(settings), auth.secret_from_environment()), 0


def cmd_add(store: Store, _settings: Settings, args: argparse.Namespace) -> Result:
    secret = auth.secret_from_environment(auth.NEW_SECRET_ENV_VAR)
    return auth.add_credential(store, str(args.actor_name), str(args.role), secret), 0


def cmd_list(store: Store, _settings: Settings, _args: argparse.Namespace) -> Result:
    return auth.list_credentials(store.conn), 0


def cmd_disable(store: Store, _settings: Settings, args: argparse.Namespace) -> Result:
    return auth.set_enabled(store, str(args.actor_name), enabled=False), 0


def cmd_enable(store: Store, _settings: Settings, args: argparse.Namespace) -> Result:
    return auth.set_enabled(store, str(args.actor_name), enabled=True), 0


def cmd_rotate(store: Store, _settings: Settings, args: argparse.Namespace) -> Result:
    secret = auth.secret_from_environment(auth.NEW_SECRET_ENV_VAR)
    if secret is None:
        raise ValidationError(
            f"set {auth.NEW_SECRET_ENV_VAR} to the new secret",
            code="authentication_required",
        )
    return auth.rotate_secret(store, str(args.actor_name), secret), 0


def cmd_whoami(store: Store, _settings: Settings, _args: argparse.Namespace) -> Result:
    return auth_verify.whoami(store), 0
