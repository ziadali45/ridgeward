"""Argument parsing and program entry point.

Exit-code contract: 0 answered, 1 negative or partial answer,
2 unusable input or environment. Errors render as one line of text or,
with ``--json``, as an object with a stable ``error`` code.

Command definitions live in the ``parser_*`` modules and handlers in the
``handlers_*`` modules, split by operational area so neither side grows
into a god file as command groups are added.
"""

import argparse
import logging
import sys
from collections.abc import Callable
from pathlib import Path

from ridgeward import (
    __version__,
    auth,
    auth_verify,
    backup,
    cli_journal,
    error_journal,
)
from ridgeward.cli_commands import add_all_commands
from ridgeward.config import LOG_LEVELS, resolve_settings
from ridgeward.error_tracking import capture_internal_error, init_error_tracking
from ridgeward.errors import RidgewardError
from ridgeward.observability import configure_logging, log_event
from ridgeward.render import render
from ridgeward.store import Store

Handler = Callable[[Store, object, argparse.Namespace], tuple[object, int]]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ridgeward", description="Ski patrol and mountain rescue operations."
    )
    parser.add_argument(
        "--db", help="database path (default: $RIDGEWARD_DB or ~/.ridgeward/ridgeward.db)"
    )
    parser.add_argument("--actor", help="who is making a change (or $RIDGEWARD_ACTOR)")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of text")
    parser.add_argument(
        "--log-level",
        choices=LOG_LEVELS,
        help="structured log level on stderr (default: $RIDGEWARD_LOG_LEVEL or warning)",
    )
    parser.add_argument("--version", action="version", version=f"ridgeward {__version__}")
    parser.set_defaults(handler=None, creates_db=False, restore=False)
    sub = parser.add_subparsers(dest="command", required=True)

    add_all_commands(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = resolve_settings(args.db, args.actor, args.json, log_level=args.log_level)
    logger = configure_logging(settings.log_level)
    init_error_tracking(settings.sentry_dsn, settings.sentry_environment)
    path = cli_journal.command_path(args)
    log_event(logger, logging.INFO, "command_started", command=path)
    store: Store | None = None
    try:
        if args.restore:
            auth_verify.authorize_restore(
                Path(args.source),
                settings.actor,
                auth.secret_from_environment(prompt=False),
                current=settings.db_path,
            )
            payload: object = backup.restore_database(
                settings.db_path, Path(args.source), force=args.force
            )
            print(render(payload, json_output=settings.json_output))
            return 0
        store = Store(settings.db_path).open(create=bool(args.creates_db))
        # Authenticate once and arm the store: after bootstrap every
        # mutation needs an authenticated actor with a mutating role,
        # enforced at the write-transaction boundary.
        auth_verify.prepare(store, settings.actor, auth.secret_from_environment(prompt=False))
        handler: Handler = args.handler
        payload, exit_code = handler(store, settings, args)
    except RidgewardError as exc:
        log_event(logger, logging.INFO, "command_failed", command=path, error=exc.code)
        cli_journal.journal_best_effort(
            store,
            logger,
            error_journal.ErrorEvent(
                code=exc.code,
                exit_code=exc.exit_code,
                command=path,
                actor=settings.actor or "",
                message=exc.message,
            ),
        )
        if settings.json_output:
            print(render(exc.to_dict(), json_output=True), file=sys.stderr)
        else:
            print(f"error [{exc.code}]: {exc.message}", file=sys.stderr)
        return exc.exit_code
    except Exception as exc:
        # An unexpected failure is still tracked, not a traceback:
        # the journal and the structured log carry the exception
        # type, the operator gets a stable code and a generic
        # message (the exception text may carry record contents),
        # and the exit-code contract holds. KeyboardInterrupt and
        # SystemExit are BaseExceptions and still propagate.
        log_event(
            logger,
            logging.ERROR,
            "command_internal_error",
            command=path,
            error=type(exc).__name__,
        )
        capture_internal_error(exc, path)
        cli_journal.journal_best_effort(
            store,
            logger,
            error_journal.ErrorEvent(
                code="internal_error",
                exit_code=2,
                command=path,
                actor=settings.actor or "",
                message=f"internal error: {type(exc).__name__}",
            ),
        )
        if settings.json_output:
            print(
                render(
                    {"error": "internal_error", "message": "internal error"},
                    json_output=True,
                ),
                file=sys.stderr,
            )
        else:
            print("error [internal_error]: internal error", file=sys.stderr)
        return 2
    finally:
        if store is not None:
            store.close()
    log_event(logger, logging.INFO, "command_finished", command=path, exit_code=exit_code)
    if isinstance(payload, str):
        sys.stdout.write(payload)
    else:
        print(render(payload, json_output=settings.json_output))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
