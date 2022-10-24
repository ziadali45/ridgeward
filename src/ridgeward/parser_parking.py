"""Argument definitions for the parking group.

Each leaf is one data row in the spec language shared with the
terrain parser: ``--flag!`` required, ``--flag:int`` typed,
``--flag:default:CHOICES`` a default plus a vocab_parking choice
tuple, ``--flag:flag`` a boolean switch, bare tokens positionals.
"""

from __future__ import annotations

import argparse
from typing import Any

from ridgeward import handlers_parking as h
from ridgeward import vocab_parking
from ridgeward.parser_terrain import add_spec_group

_LEAVES: tuple[tuple[str, str, Any, str], ...] = (
    (
        "lot-add",
        "register a lot in a zone: capacity, EV/accessible mix, rates",
        h.cmd_lot_add,
        "code --name! --zone! --capacity!:int --ev-spaces:int=0 "
        "--accessible-spaces:int=0 --status:open:LOT_STATUSES "
        "--hourly-cents:int=0 --overstay-cents-per-hour:int=0 "
        "--lost-ticket-fee-cents:int=0 --grace-minutes:int=0 "
        "--max-stay-minutes:int=0 --notes",
    ),
    (
        "lot-list",
        "lots with live occupancy and free spaces; full-only exits 1",
        h.cmd_lot_list,
        "--status:LOT_STATUSES --zone --full-only:flag --search",
    ),
    (
        "lot-show",
        "one lot with its permits, vehicles inside, open incidents",
        h.cmd_lot_show,
        "code",
    ),
    (
        "lot-update",
        "correct a lot, resize it, reprice it, or close it",
        h.cmd_lot_update,
        "code --name --capacity:int --ev-spaces:int --accessible-spaces:int "
        "--status:LOT_STATUSES --hourly-cents:int "
        "--overstay-cents-per-hour:int --lost-ticket-fee-cents:int "
        "--grace-minutes:int --max-stay-minutes:int --notes",
    ),
    (
        "permit-add",
        "sell a season, day, or employee permit for one plate",
        h.cmd_permit_add,
        "code --kind!:PERMIT_KINDS --plate! --holder! --valid-from! "
        "--valid-until! --price-cents!:int --lot --sold-on --notes",
    ),
    (
        "permit-list",
        "permits with derived activity on a date; active-only filters",
        h.cmd_permit_list,
        "--kind:PERMIT_KINDS --status:PERMIT_STATUSES --lot --plate "
        "--active-only:flag --as-of --search",
    ),
    (
        "permit-refund",
        "refund the unused validity pro-rata; reason required",
        h.cmd_permit_refund,
        "code --refund-on --reason",
    ),
    (
        "entry-add",
        "scan a plate in; full lots and duplicate plates refused",
        h.cmd_entry_add,
        "code --lot! --plate! --space-kind:standard:SPACE_KINDS --entered-at --notes",
    ),
    (
        "entry-list",
        "entry scans with permit coverage and settled charges",
        h.cmd_entry_list,
        "--lot --status:ENTRY_STATUSES --plate --from-on --to-on --search",
    ),
    (
        "entry-exit",
        "scan out and settle hourly, overstay, or lost-ticket cents",
        h.cmd_entry_exit,
        "code --exited-at --lost-ticket:flag",
    ),
    (
        "route-add",
        "register a shuttle route from origin to destination",
        h.cmd_route_add,
        "code --name! --origin! --destination! --status:active:ROUTE_STATUSES --notes",
    ),
    (
        "route-list",
        "routes with stop, schedule, run, and passenger counts",
        h.cmd_route_list,
        "--status:ROUTE_STATUSES --search",
    ),
    (
        "stop-add",
        "add a sequenced stop; offsets must rise with sequence",
        h.cmd_stop_add,
        "code --route! --name! --sequence!:int --minute-offset:int=0 --lot --notes",
    ),
    (
        "stop-list",
        "stops in route sequence, optionally at one lot",
        h.cmd_stop_list,
        "--route --lot --search",
    ),
    (
        "schedule-add",
        "add a headway schedule window for a day kind",
        h.cmd_schedule_add,
        "code --route! --day-kind!:DAY_KINDS --first-minute!:int "
        "--last-minute!:int --headway-minutes!:int --notes",
    ),
    (
        "run-add",
        "schedule a run: active driver, vehicle, window, seats",
        h.cmd_run_add,
        "code --route! --driver! --vehicle-code! --scheduled-start! "
        "--scheduled-end! --seats!:int --notes",
    ),
    (
        "run-list",
        "runs with scheduled and actual minutes and signed delay",
        h.cmd_run_list,
        "--route --driver --status:RUN_STATUSES --from-on --to-on",
    ),
    (
        "run-complete",
        "finish a run with passengers and delay, or cancel it",
        h.cmd_run_complete,
        "code --actual-start --actual-end --boarded:int=0 --alighted:int=0 --cancelled:flag",
    ),
    (
        "incident-add",
        "log a lot incident: abandoned, blocked, break-in, and more",
        h.cmd_incident_add,
        "code --lot! --kind!:INCIDENT_KINDS --description! --plate "
        "--severity:minor:INCIDENT_SEVERITIES --occurred-at --notes",
    ),
    (
        "incident-list",
        "lot incidents with tow company, fee, and resolution",
        h.cmd_incident_list,
        "--lot --status:INCIDENT_STATUSES --kind:INCIDENT_KINDS "
        "--severity:INCIDENT_SEVERITIES --from-on --to-on --search",
    ),
    (
        "incident-resolve",
        "resolve an incident or tow its vehicle, closing its entry",
        h.cmd_incident_resolve,
        "code --outcome!:INCIDENT_OUTCOMES --resolution --resolved-at "
        "--tow-company --tow-fee-cents:int=0",
    ),
    (
        "summary",
        "day counts, occupancy, money, runs; exits 1 on problems",
        h.cmd_summary,
        "--as-of",
    ),
    (
        "occupancy",
        "live occupancy per lot; exits 1 when any lot is full",
        h.cmd_occupancy,
        "--lot",
    ),
    (
        "revenue",
        "permit, exit, and tow cents by lot or day, refunds netted",
        h.cmd_revenue,
        "--by:lot:REVENUE_GROUPINGS --from-on --to-on",
    ),
    (
        "shuttle-report",
        "runs, passengers, load, and delay per route; exits 1 on problems",
        h.cmd_shuttle_report,
        "--route --from-on --to-on",
    ),
)


def add_parking_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    add_spec_group(
        sub,
        name="parking",
        help_text="lots, permits, entry scans, shuttle routes and runs, parking reports",
        dest="parking_command",
        leaves=_LEAVES,
        vocab=vocab_parking,
    )
