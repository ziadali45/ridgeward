"""Argument definitions for lift operations, inside the ``lift`` group.

The ``lift`` namespace already carries evacuation plans and events;
operations leaves join it rather than splitting lift commands across
two groups. Each leaf is one data row in the spec language shared
with the terrain parser: ``--flag!`` required, ``--flag:int`` typed,
``--flag:default:CHOICES`` a default plus a vocab_lifts choice tuple,
``--flag:flag`` a boolean switch, bare tokens positionals.
"""

from __future__ import annotations

import argparse
from typing import Any

from ridgeward import handlers_lifts as h
from ridgeward import vocab_lifts
from ridgeward.parser_terrain import add_spec_argument

_LEAVES: tuple[tuple[str, str, Any, str], ...] = (
    (
        "lift-add",
        "register a lift in a zone; it lands in standby with its blockers",
        h.cmd_lift_add,
        "code --zone! --name! --kind!:LIFT_KINDS --capacity-per-hour!:int "
        "--length-m!:int --vertical-m!:int --carriers!:int "
        "--wind-limit-kmh:int=60 --installed-on --notes",
    ),
    (
        "lift-list",
        "lift register with check, inspection, and defect state",
        h.cmd_lift_list,
        "--status:LIFT_STATUSES --kind:LIFT_KINDS --zone --search --as-of",
    ),
    ("lift-show", "one lift with defects, checks, inspections, days", h.cmd_lift_show, "code"),
    (
        "lift-status",
        "manual status move; operating is earned by open and left by close",
        h.cmd_lift_status,
        "code status:LIFT_STATUSES",
    ),
    (
        "lift-update",
        "correct name, capacity, carriers, wind limit, or notes",
        h.cmd_lift_update,
        "code --name --capacity-per-hour:int --carriers:int --wind-limit-kmh:int --notes",
    ),
    (
        "check-record",
        "daily pre-operation check; a failed critical item drops to maintenance",
        h.cmd_check_record,
        "--lift! --checker! --results! --checked-at --notes",
    ),
    (
        "check-list",
        "pre-operation check history, newest first",
        h.cmd_check_list,
        "--lift --result:CHECK_RESULTS --from-on --to-on",
    ),
    ("check-show", "one check with every item result", h.cmd_check_show, "check_id:int"),
    (
        "checks-missing",
        "standby/operating lifts unchecked on a day; exits 1 when any",
        h.cmd_checks_missing,
        "--as-of",
    ),
    (
        "defect-add",
        "report a defect; critical forces maintenance and stops the day",
        h.cmd_defect_add,
        "code --lift! --title! --reported-by! "
        "--severity:normal:DEFECT_SEVERITIES --reported-at --notes",
    ),
    (
        "defect-list",
        "defects by severity; open-only exits 1 when any are open",
        h.cmd_defect_list,
        "--lift --status:DEFECT_STATUSES --severity:DEFECT_SEVERITIES "
        "--open-only:flag --search",
    ),
    ("defect-show", "one defect", h.cmd_defect_show, "code"),
    (
        "defect-advance",
        "move a defect; resolving needs a resolution and frees standby",
        h.cmd_defect_advance,
        "code status:DEFECT_STATUSES --at --resolution",
    ),
    (
        "inspection-record",
        "monthly/annual inspection; fail closes the lift until a pass",
        h.cmd_inspection_record,
        "--lift! --inspector! --kind!:INSPECTION_KINDS "
        "--result!:INSPECTION_RESULTS --inspected-on --at --notes",
    ),
    (
        "inspection-list",
        "inspection history, newest first",
        h.cmd_inspection_list,
        "--lift --kind:INSPECTION_KINDS --result:INSPECTION_RESULTS",
    ),
    (
        "inspections-due",
        "lifts whose inspection is overdue, failed, or never done; exits 1",
        h.cmd_inspections_due,
        "--as-of",
    ),
    (
        "open",
        "open the operating day; check, inspection, defects, wind must allow",
        h.cmd_open,
        "code --operator! --at --wind-kmh:int --notes",
    ),
    (
        "close",
        "close the operating day back to standby, ending any hold",
        h.cmd_close,
        "code --at --reason:scheduled",
    ),
    (
        "hold",
        "start a wind hold on a running lift",
        h.cmd_hold,
        "code --wind-kmh!:int --reason! --at",
    ),
    ("resume", "end the active wind hold", h.cmd_resume, "code --at"),
    (
        "log-list",
        "operating days with exact minutes and hold downtime",
        h.cmd_log_list,
        "--lift --status:OPERATION_STATUSES --from-on --to-on",
    ),
    (
        "ops-summary",
        "lift counts and problems; exits 1 when attention is needed",
        h.cmd_ops_summary,
        "--as-of",
    ),
    (
        "downtime",
        "per-lift downtime and availability; exits 1 when any lift lost time",
        h.cmd_downtime,
        "--lift --from-on --to-on",
    ),
    (
        "wind-holds",
        "per-lift wind-hold totals; exits 1 when any hold occurred",
        h.cmd_wind_holds,
        "--lift --from-on --to-on",
    ),
)


def add_lift_ops_leaves(
    lift_sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Attach the operations leaves to the existing lift subparsers."""
    for leaf_name, leaf_help, handler, spec in _LEAVES:
        leaf = lift_sub.add_parser(leaf_name, help=leaf_help)
        for token in spec.split():
            add_spec_argument(leaf, token, vocab_lifts)
        leaf.set_defaults(handler=handler)
