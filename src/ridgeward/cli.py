"""Argument parsing and program entry point.

Exit-code contract: 0 answered, 1 negative or partial answer,
2 unusable input or environment. Errors render as one line of text or,
with ``--json``, as an object with a stable ``error`` code.

Command definitions live in the ``parser_*`` modules and handlers in the
``handlers_*`` modules, split by operational area so neither side grows
into a god file as command groups are added.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable
from pathlib import Path

from ridgeward import (
    __version__,
    auth,
    backup,
    error_journal,
    parser_asset,
    parser_auth,
    parser_banquet,
    parser_command,
    parser_commerce,
    parser_debrief,
    parser_dining,
    parser_events,
    parser_facilities,
    parser_field,
    parser_forecast,
    parser_guest,
    parser_k9,
    parser_kids,
    parser_lodge,
    parser_loyalty,
    parser_mountain,
    parser_ops,
    parser_ops_analytics,
    parser_parking,
    parser_patrol,
    parser_people,
    parser_response,
    parser_retail,
    parser_schedule,
    parser_school,
    parser_snowmaking,
    parser_spa,
    parser_terrain,
    parser_ticketing,
    parser_tour,
    parser_wellness,
)
from ridgeward.config import LOG_LEVELS, resolve_settings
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

    parser_ops.add_core_commands(sub)
    parser_patrol.add_member_commands(sub)
    parser_patrol.add_zone_commands(sub)
    parser_patrol.add_shift_commands(sub)
    parser_ops.add_incident_commands(sub)
    parser_ops.add_equipment_commands(sub)
    parser_ops.add_condition_commands(sub)
    parser_ops.add_report_commands(sub)
    parser_response.add_team_commands(sub)
    parser_response.add_dispatch_commands(sub)
    parser_response.add_mutual_aid_commands(sub)
    parser_response.add_patient_commands(sub)
    parser_mountain.add_avalanche_commands(sub)
    parser_mountain.add_lift_commands(sub)
    parser_mountain.add_search_commands(sub)
    parser_patrol.add_training_commands(sub)
    parser_patrol.add_roster_commands(sub)
    parser_field.add_weather_commands(sub)
    parser_field.add_snowpack_commands(sub)
    parser_field.add_fleet_commands(sub)
    parser_field.add_grooming_commands(sub)
    parser_field.add_radio_commands(sub)
    parser_field.add_billing_commands(sub)
    parser_people.add_volunteer_commands(sub)
    parser_people.add_safety_commands(sub)
    parser_command.add_command_commands(sub)
    parser_command.add_heli_commands(sub)
    parser_command.add_permit_commands(sub)
    parser_forecast.add_forecast_commands(sub)
    parser_schedule.add_schedule_commands(sub)
    parser_asset.add_asset_commands(sub)
    parser_terrain.add_terrain_commands(sub)
    parser_debrief.add_debrief_commands(sub)
    parser_wellness.add_wellness_commands(sub)
    parser_snowmaking.add_snowmaking_commands(sub)
    parser_facilities.add_facility_commands(sub)
    parser_k9.add_k9_commands(sub)
    parser_auth.add_auth_commands(sub)
    parser_ticketing.add_ticketing_commands(sub)
    parser_school.add_school_commands(sub)
    parser_events.add_event_commands(sub)
    parser_guest.add_guest_commands(sub)
    parser_dining.add_dining_commands(sub)
    parser_parking.add_parking_commands(sub)
    parser_retail.add_retail_commands(sub)
    parser_tour.add_tour_commands(sub)
    parser_kids.add_kids_commands(sub)
    parser_spa.add_spa_commands(sub)
    parser_lodge.add_lodge_commands(sub)
    parser_banquet.add_banquet_commands(sub)
    parser_loyalty.add_loyalty_commands(sub)
    parser_commerce.add_commerce_commands(sub)
    parser_ops_analytics.add_ops_analytics_commands(sub)
    return parser


def command_path(args: argparse.Namespace) -> str:
    """The full leaf command, e.g. ``member show`` rather than ``member``.

    Error tracking and structured logs name the leaf so a refusal can
    be traced to the exact command that produced it. The top-level
    dest is ``command`` and each group adds one ``<group>_command``
    dest; both are read from the parsed namespace, never from raw
    argv, so flag values cannot leak into the recorded path.
    """
    parts = [str(args.command)] if args.command else []
    parts.extend(
        str(value)
        for key, value in vars(args).items()
        if key.endswith("_command") and isinstance(value, str) and value
    )
    return " ".join(parts)


def _journal_best_effort(
    store: Store | None,
    logger: logging.Logger,
    *,
    code: str,
    exit_code: int,
    command: str,
    actor: str,
    message: str,
) -> None:
    """Record one error event, never masking the original error.

    The journal is best-effort evidence: if the write itself fails
    -- a locked or damaged database is exactly when errors matter
    -- the failure is logged by exception type only and the
    original error still renders with its own code and exit.
    """
    if store is None:
        return
    try:
        error_journal.record(
            store.conn,
            code=code,
            exit_code=exit_code,
            command=command,
            actor=actor,
            message=message,
        )
    except Exception as journal_exc:
        log_event(
            logger,
            logging.WARNING,
            "error_journal_failed",
            error=type(journal_exc).__name__,
        )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = resolve_settings(args.db, args.actor, args.json, log_level=args.log_level)
    logger = configure_logging(settings.log_level)
    path = command_path(args)
    log_event(logger, logging.INFO, "command_started", command=path)
    store: Store | None = None
    try:
        if args.restore:
            auth.authorize_restore(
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
        auth.prepare(store, settings.actor, auth.secret_from_environment(prompt=False))
        handler: Handler = args.handler
        payload, exit_code = handler(store, settings, args)
    except RidgewardError as exc:
        log_event(logger, logging.INFO, "command_failed", command=path, error=exc.code)
        _journal_best_effort(
            store,
            logger,
            code=exc.code,
            exit_code=exc.exit_code,
            command=path,
            actor=settings.actor or "",
            message=exc.message,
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
        _journal_best_effort(
            store,
            logger,
            code="internal_error",
            exit_code=2,
            command=path,
            actor=settings.actor or "",
            message=f"internal error: {type(exc).__name__}",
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
