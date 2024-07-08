"""Argument definitions for the facility group.

Declared as spec leaves (see ``parser_spec``): facilities,
building systems, work orders, inspections, and contractors
state their flags as data instead of repeating the parser
plumbing per leaf. The ``--from``/``--to`` window flags state
their dests in the spec, as the handlers read ``from_on`` and
``to_on``.
"""

from __future__ import annotations

from ridgeward import handlers_facilities as handlers
from ridgeward import vocab_facilities as vocab
from ridgeward.parser_spec import Leaf, spec_adder

_LEAVES: tuple[Leaf, ...] = (
    (
        "add",
        "register a facility",
        handlers.cmd_add,
        "code --name! --kind!:FACILITY_KINDS --zone "
        "--status:open:FACILITY_STATUSES --capacity:int=0 --opened-on --notes",
    ),
    (
        "list",
        "list facilities",
        handlers.cmd_list,
        "--status:FACILITY_STATUSES --kind:FACILITY_KINDS --zone --search",
    ),
    ("show", "one facility with counts", handlers.cmd_show, "code --as-of"),
    (
        "status",
        "set facility status",
        handlers.cmd_status,
        "code status:FACILITY_STATUSES --reason",
    ),
    (
        "update",
        "update facility details",
        handlers.cmd_update,
        "code --name --capacity:int --zone --clear-zone:flag --notes",
    ),
    (
        "system-add",
        "register a building system",
        handlers.cmd_system_add,
        "code --facility! --kind!:SYSTEM_KINDS --installed-on! "
        "--service-interval-days!:int --status:operational:SYSTEM_STATUSES --notes",
    ),
    (
        "system-list",
        "list building systems with due dates",
        handlers.cmd_system_list,
        "--facility --kind:SYSTEM_KINDS --status:SYSTEM_STATUSES --as-of",
    ),
    ("system-show", "one building system", handlers.cmd_system_show, "code --as-of"),
    (
        "service-record",
        "record a system service; critical failure restricts",
        handlers.cmd_service_record,
        "--system! --on-date --result!:SERVICE_RESULTS --member "
        "--contractor --cost-cents:int=0 --notes",
    ),
    (
        "service-overdue",
        "systems past their service due date; exits 1",
        handlers.cmd_service_overdue,
        "--facility --as-of",
    ),
    (
        "work-add",
        "open a work order",
        handlers.cmd_work_add,
        "code --facility! --title! --category!:WORK_CATEGORIES "
        "--priority:normal:WORK_PRIORITIES --requested-by! --assigned-member "
        "--contractor --opened-on --due-on! --estimated-cost-cents:int=0 --notes",
    ),
    (
        "work-list",
        "list work orders",
        handlers.cmd_work_list,
        "--facility --status:WORK_STATUSES --priority:WORK_PRIORITIES "
        "--category:WORK_CATEGORIES --contractor --assigned-member --as-of",
    ),
    ("work-show", "one work order", handlers.cmd_work_show, "code --as-of"),
    (
        "work-advance",
        "move a work order; blocked needs a reason, done needs cost and note",
        handlers.cmd_work_advance,
        "code --status!:WORK_STATUSES --blocked-reason "
        "--actual-cost-cents:int --completion-note --completed-on",
    ),
    (
        "work-overdue",
        "open work orders past due; exits 1",
        handlers.cmd_work_overdue,
        "--facility --as-of",
    ),
    (
        "work-aging",
        "open work aging buckets; exits 1 when any overdue",
        handlers.cmd_work_aging,
        "--as-of",
    ),
    (
        "inspection-record",
        "record an inspection; failed fire closes the facility",
        handlers.cmd_inspection_record,
        "code --facility! --inspector! --on-date --kind!:INSPECTION_KINDS "
        "--result!:INSPECTION_RESULTS --findings-count:int=0 "
        "--next-due-on! --notes",
    ),
    (
        "inspection-list",
        "list inspections",
        handlers.cmd_inspection_list,
        "--facility --kind:INSPECTION_KINDS --result:INSPECTION_RESULTS "
        "--from>from_on --to>to_on --as-of",
    ),
    (
        "inspection-overdue",
        "latest inspections past next due; exits 1",
        handlers.cmd_inspection_overdue,
        "--facility --as-of",
    ),
    (
        "contractor-add",
        "register a contractor",
        handlers.cmd_contractor_add,
        "code --name! --trade!:CONTRACTOR_TRADES "
        "--insurance-expires-on! --email --phone "
        "--status:active:CONTRACTOR_STATUSES --notes",
    ),
    (
        "contractor-list",
        "list contractors",
        handlers.cmd_contractor_list,
        "--status:CONTRACTOR_STATUSES --trade:CONTRACTOR_TRADES --search --as-of",
    ),
    (
        "contractor-expiring",
        "insurance expired or expiring in window; exits 1",
        handlers.cmd_contractor_expiring,
        "--within-days:int=@DEFAULT_INSURANCE_WINDOW_DAYS --as-of",
    ),
    (
        "summary",
        "facility attention summary; exits 1 when attention needed",
        handlers.cmd_summary,
        "--as-of --from>from_on --to>to_on",
    ),
    (
        "spend",
        "spend by category and facility in window, exact cents",
        handlers.cmd_spend,
        "--from>from_on --to>to_on --as-of",
    ),
    (
        "contractor-workload",
        "contractor open load and window spend; exits 1 on overdue/uninsured open work",
        handlers.cmd_contractor_workload,
        "--from>from_on --to>to_on --as-of",
    ),
)

add_facility_commands = spec_adder(
    "facility",
    "base facilities, systems, work orders, inspections",
    _LEAVES,
    vocab,
)
