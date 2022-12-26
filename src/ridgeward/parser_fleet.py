"""Argument definitions for the fleet workshop leaves.

The base register leaves (vehicle, maintenance, fuel, summary)
live in parser_field; these workshop leaves join the same
``fleet`` group through the spec language shared with the terrain
parser: ``--flag!`` required, ``--flag:int`` typed,
``--flag:default:CHOICES`` a default plus a vocab_fleet choice
tuple, ``--flag:flag`` a boolean switch, bare tokens positionals.
"""

from __future__ import annotations

import argparse
from typing import Any

from ridgeward import handlers_fleet as h
from ridgeward import vocab_fleet
from ridgeward.parser_terrain import add_spec_argument

_LEAVES: tuple[tuple[str, str, Any, str], ...] = (
    (
        "vehicle-reading",
        "record exact odometer and engine-hour readings",
        h.cmd_vehicle_reading,
        "code --odometer-km:int --engine-hours:int",
    ),
    (
        "service-add",
        "recurring service by exact hours and/or kilometres",
        h.cmd_service_add,
        "code --vehicle! --kind!:SERVICE_KINDS --interval-hours:int "
        "--interval-km:int --last-hours:int --last-km:int --last-on --notes",
    ),
    (
        "service-list",
        "service schedules with derived due state",
        h.cmd_service_list,
        "--vehicle --kind:SERVICE_KINDS --status:SERVICE_STATUSES --state",
    ),
    (
        "service-complete",
        "complete a service; baseline and meters advance",
        h.cmd_service_complete,
        "code --cost-cents!:int --done-on --odometer-km:int --engine-hours:int --notes",
    ),
    (
        "service-due",
        "services due soon or overdue; exits 1 when any",
        h.cmd_service_due,
        "--vehicle",
    ),
    (
        "work-add",
        "open a work order against a vehicle fault",
        h.cmd_work_add,
        "code --vehicle! --fault! --priority:normal:WORK_PRIORITIES --opened-on --notes",
    ),
    (
        "work-list",
        "work orders, critical first, with exact totals",
        h.cmd_work_list,
        "--vehicle --status:WORK_STATUSES --priority:WORK_PRIORITIES",
    ),
    ("work-show", "one work order with parts and labour lines", h.cmd_work_show, "code"),
    (
        "work-part-add",
        "parts line at exact unit cents",
        h.cmd_work_part_add,
        "code --name! --quantity!:int --unit-cents!:int",
    ),
    (
        "work-labour-add",
        "labour line: exact minutes at an hourly rate",
        h.cmd_work_labour_add,
        "code --minutes!:int --rate-cents-per-hour!:int --member --mechanic --worked-on",
    ),
    (
        "work-close",
        "close earned: parts and labour recorded or declared none",
        h.cmd_work_close,
        "code --resolution! --none-parts:flag --none-labour:flag --closed-on",
    ),
    (
        "fuel-report",
        "fuel totals and exact consumption per hour and 100 km",
        h.cmd_fuel_report,
        "--vehicle --from-on --to-on",
    ),
    (
        "inspection-add",
        "open a daily inspection with exact meter readings",
        h.cmd_inspection_add,
        "code --vehicle! --inspector! --inspected-on --odometer-km:int "
        "--engine-hours:int --notes",
    ),
    (
        "inspection-item-add",
        "record one daily-check item and defect severity",
        h.cmd_inspection_item_add,
        "code --item!:INSPECTION_ITEMS --result!:INSPECTION_RESULTS "
        "--severity:none:DEFECT_SEVERITIES --notes",
    ),
    (
        "inspection-list",
        "daily inspections with derived verdicts",
        h.cmd_inspection_list,
        "--vehicle --status:INSPECTION_STATUSES --result",
    ),
    (
        "inspection-complete",
        "complete earned: every item recorded, verdict derived",
        h.cmd_inspection_complete,
        "code",
    ),
    (
        "wear-add",
        "tyre or track wear in tenths of a millimetre",
        h.cmd_wear_add,
        "--vehicle! --component!:WEAR_COMPONENTS --position!:WEAR_POSITIONS "
        "--remaining-tenths-mm!:int --limit-tenths-mm!:int --measured-on "
        "--odometer-km:int --engine-hours:int --notes",
    ),
    (
        "wear-list",
        "wear measurements with derived ok, worn, critical state",
        h.cmd_wear_list,
        "--vehicle --component:WEAR_COMPONENTS --latest-only:flag --state",
    ),
    (
        "licence-add",
        "operator licence for one vehicle kind",
        h.cmd_licence_add,
        "code --member! --vehicle-kind!:VEHICLE_KINDS --licence-number! "
        "--issued-on! --expires-on! --notes",
    ),
    (
        "licence-list",
        "operator licences by member and kind",
        h.cmd_licence_list,
        "--member --vehicle-kind:VEHICLE_KINDS --status:LICENCE_STATUSES",
    ),
    (
        "operator-assign",
        "assign a licensed operator; overlaps refused",
        h.cmd_operator_assign,
        "code --vehicle! --member! --starts-at! --ends-at! --purpose --notes",
    ),
    (
        "operator-list",
        "operator assignments by vehicle, member, or day",
        h.cmd_operator_list,
        "--vehicle --member --status:ASSIGNMENT_STATUSES --on",
    ),
    (
        "availability",
        "vehicle readiness with every hold named; exits 1 when held",
        h.cmd_availability,
        "--kind:VEHICLE_KINDS",
    ),
    (
        "cost-report",
        "settled workshop spend and open commitments, exact cents",
        h.cmd_cost_report,
        "--vehicle --from-on --to-on",
    ),
)


def add_fleet_workshop_commands(
    f_sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Attach the workshop leaves to the existing fleet group."""
    for leaf_name, leaf_help, handler, spec in _LEAVES:
        leaf = f_sub.add_parser(leaf_name, help=leaf_help)
        for token in spec.split():
            add_spec_argument(leaf, token, vocab_fleet)
        leaf.set_defaults(handler=handler)
