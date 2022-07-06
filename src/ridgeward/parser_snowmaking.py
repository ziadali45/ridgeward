"""Argument definitions for the snowmaking group.

Each leaf is one data row in the spec language shared with the
terrain parser: ``--flag!`` required, ``--flag:int`` typed,
``--flag:default:CHOICES`` a default plus a vocab_snowmaking choice
tuple, ``--flag:flag`` a boolean switch, bare tokens positionals.
"""

from __future__ import annotations

import argparse
from typing import Any

from ridgeward import handlers_snowmaking as h
from ridgeward import vocab_snowmaking
from ridgeward.parser_terrain import add_spec_group

_LEAVES: tuple[tuple[str, str, Any, str], ...] = (
    (
        "gun-add",
        "register a snow gun in a zone",
        h.cmd_gun_add,
        "code --zone! --name! --kind!:GUN_KINDS --rated-flow-lpm!:int --installed-on --notes",
    ),
    (
        "gun-list",
        "list snow guns with season production totals",
        h.cmd_gun_list,
        "--status:GUN_STATUSES --kind:GUN_KINDS --zone --search",
    ),
    ("gun-show", "one snow gun with its runs and service tasks", h.cmd_gun_show, "code"),
    (
        "gun-status",
        "move a gun to maintenance, ready, or retired (running is earned)",
        h.cmd_gun_status,
        "code status:GUN_STATUSES",
    ),
    (
        "gun-update",
        "correct gun name, rated flow, or notes",
        h.cmd_gun_update,
        "code --name --rated-flow-lpm:int --notes",
    ),
    (
        "source-add",
        "register a water source with capacity and current level",
        h.cmd_source_add,
        "code --name! --capacity-litres!:int --level-litres!:int "
        "--refill-lpm:int=0 --low-level-pct:int=20 --notes",
    ),
    (
        "source-list",
        "water sources with level percent; low-only exits 1 when any are low",
        h.cmd_source_list,
        "--low-only:flag --search",
    ),
    ("source-show", "one water source with its adjustment history", h.cmd_source_show, "code"),
    (
        "source-adjust",
        "draw or refill a source with a reason; never past empty or full",
        h.cmd_source_adjust,
        "code --kind!:ADJUSTMENT_KINDS --litres!:int --reason! --at",
    ),
    (
        "window-add",
        "record a forecast weather window with wet bulb and wind",
        h.cmd_window_add,
        "code --starts-at! --ends-at! --wet-bulb-c-x10!:int --wind-kmh!:int --notes",
    ),
    (
        "window-list",
        "forecast windows with suitability verdicts",
        h.cmd_window_list,
        "--verdict:WINDOW_VERDICTS --from-on --to-on",
    ),
    (
        "run-plan",
        "plan a production run, optionally inside a weather window",
        h.cmd_run_plan,
        "code --gun! --source! --operator! --starts-at! --ends-at! "
        "--window --planned-water-litres:int --notes",
    ),
    ("run-start", "start a planned run; the gun goes running", h.cmd_run_start, "code --at"),
    (
        "run-complete",
        "complete a started run; draws water and stops the gun",
        h.cmd_run_complete,
        "code --ended-at! --wet-bulb-c-x10!:int --water-litres!:int "
        "--energy-kwh-x10!:int --snow-depth-cm!:int",
    ),
    ("run-cancel", "cancel a planned or started run", h.cmd_run_cancel, "code"),
    (
        "run-record",
        "record a completed run after the fact; draws its water",
        h.cmd_run_record,
        "code --gun! --source! --operator! --started-at! --ended-at! "
        "--wet-bulb-c-x10!:int --water-litres!:int --energy-kwh-x10!:int "
        "--snow-depth-cm!:int --notes",
    ),
    (
        "run-list",
        "production runs with derived flow and efficiency",
        h.cmd_run_list,
        "--gun --source --operator --window --status:RUN_STATUSES --from-on --to-on",
    ),
    ("run-show", "one production run", h.cmd_run_show, "code"),
    (
        "service-add",
        "raise a gun service task; critical drops a ready gun to maintenance",
        h.cmd_service_add,
        "code --gun! --title! --due-on! --priority:normal:SERVICE_PRIORITIES "
        "--assigned --opened-on --notes",
    ),
    (
        "service-list",
        "service tasks by priority; overdue-only exits 1 when any are late",
        h.cmd_service_list,
        "--status:SERVICE_STATUSES --priority:SERVICE_PRIORITIES --gun --assigned "
        "--overdue-only:flag --as-of --search",
    ),
    (
        "service-advance",
        "move a service task; closing the last critical frees the gun",
        h.cmd_service_advance,
        "code status:SERVICE_STATUSES --on",
    ),
    (
        "service-overdue",
        "overdue service tasks; exits 1 when any",
        h.cmd_service_overdue,
        "--as-of",
    ),
    (
        "production",
        "completed production by zone, gun, or day",
        h.cmd_production,
        "--by:zone:PRODUCTION_GROUPINGS --from-on --to-on",
    ),
    (
        "season",
        "season production totals with per-kind breakdown",
        h.cmd_season,
        "--from-on --to-on",
    ),
    (
        "utilization",
        "per-gun run minutes as a share of the period",
        h.cmd_utilization,
        "--from-on! --to-on!",
    ),
    (
        "summary",
        "snowmaking counts; exits 1 on low sources or overdue service",
        h.cmd_summary,
        "--as-of",
    ),
    (
        "window-report",
        "upcoming window suitability; exits 1 when none is suitable",
        h.cmd_window_report,
        "--as-of",
    ),
)


def add_snowmaking_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    add_spec_group(
        sub,
        name="snowmaking",
        help_text="snow guns, water sources, weather windows, production runs",
        dest="snowmaking_command",
        leaves=_LEAVES,
        vocab=vocab_snowmaking,
    )
