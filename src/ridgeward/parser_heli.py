"""Argument definitions for the helicopter group.

Split from ``parser_command``: incident command posts stay
there, while landing zones, flights, and legs -- the air
side of a rescue -- declare their arguments on their own.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_command, vocab


def add_heli_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    group = sub.add_parser("heli", help="helicopter landing zones and flight requests")
    g = group.add_subparsers(dest="heli_command", required=True)

    lz_add = g.add_parser("lz-add", help="add a landing zone")
    lz_add.add_argument("code")
    lz_add.add_argument("--name", required=True)
    lz_add.add_argument("--zone")
    lz_add.add_argument("--elevation-m", type=int)
    lz_add.add_argument("--surface", default="snow", choices=vocab.LANDING_ZONE_SURFACES)
    lz_add.add_argument("--max-weight-kg", type=int, default=6000)
    lz_add.add_argument("--notes")
    lz_add.set_defaults(handler=handlers_command.cmd_lz_add)

    lz_list = g.add_parser("lz-list", help="list landing zones")
    lz_list.add_argument("--status", choices=vocab.LANDING_ZONE_STATUSES)
    lz_list.set_defaults(handler=handlers_command.cmd_lz_list)

    lz_show = g.add_parser("lz-show", help="show one landing zone")
    lz_show.add_argument("code")
    lz_show.set_defaults(handler=handlers_command.cmd_lz_show)

    lz_status = g.add_parser("lz-status", help="change a landing zone status")
    lz_status.add_argument("code")
    lz_status.add_argument("status", choices=vocab.LANDING_ZONE_STATUSES)
    lz_status.set_defaults(handler=handlers_command.cmd_lz_status)

    flight_add = g.add_parser("flight-add", help="request a flight")
    flight_add.add_argument("code")
    flight_add.add_argument("--kind", required=True, choices=vocab.FLIGHT_KINDS)
    flight_add.add_argument("--incident")
    flight_add.add_argument("--priority", default="normal", choices=vocab.OBJECTIVE_PRIORITIES)
    flight_add.add_argument("--patient-count", type=int, default=0)
    flight_add.add_argument("--pickup-lz")
    flight_add.add_argument("--dropoff-lz")
    flight_add.add_argument("--aircraft-weight-kg", type=int)
    flight_add.add_argument("--wind-kph", type=int)
    flight_add.add_argument("--visibility-m", type=int)
    flight_add.add_argument("--ceiling-m", type=int)
    flight_add.add_argument("--notes")
    flight_add.set_defaults(handler=handlers_command.cmd_flight_add)

    flight_list = g.add_parser("flight-list", help="list flight requests")
    flight_list.add_argument("--status", choices=vocab.FLIGHT_STATUSES)
    flight_list.add_argument("--kind", choices=vocab.FLIGHT_KINDS)
    flight_list.set_defaults(handler=handlers_command.cmd_flight_list)

    flight_show = g.add_parser("flight-show", help="show one flight request")
    flight_show.add_argument("code")
    flight_show.set_defaults(handler=handlers_command.cmd_flight_show)

    flight_advance = g.add_parser("flight-advance", help="approve, launch, complete, decline")
    flight_advance.add_argument("code")
    flight_advance.add_argument("status", choices=vocab.FLIGHT_STATUSES)
    flight_advance.add_argument("--reason")
    flight_advance.set_defaults(handler=handlers_command.cmd_flight_advance)

    leg_add = g.add_parser("leg-add", help="record a flight leg")
    leg_add.add_argument("--flight", required=True)
    leg_add.add_argument("--kind", required=True, choices=vocab.FLIGHT_LEG_KINDS)
    leg_add.add_argument("--started-at")
    leg_add.add_argument("--ended-at")
    leg_add.add_argument("--load-kg", type=int)
    leg_add.add_argument("--notes")
    leg_add.set_defaults(handler=handlers_command.cmd_leg_add)

    leg_close = g.add_parser("leg-close", help="close the open flight leg")
    leg_close.add_argument("--flight", required=True)
    leg_close.add_argument("--ended-at")
    leg_close.set_defaults(handler=handlers_command.cmd_leg_close)

    leg_list = g.add_parser("leg-list", help="list flight legs")
    leg_list.add_argument("--flight", required=True)
    leg_list.set_defaults(handler=handlers_command.cmd_leg_list)

    summary = g.add_parser("summary", help="helicopter summary")
    summary.set_defaults(handler=handlers_command.cmd_heli_summary)
