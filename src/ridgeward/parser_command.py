"""Argument definitions for the incident command group."""

from __future__ import annotations

from ridgeward import handlers_command as h
from ridgeward import vocab
from ridgeward.parser_spec import Leaf, spec_adder

_LEAVES: tuple[Leaf, ...] = (
    (
        "post-add",
        "create a command post for an incident",
        h.cmd_post_add,
        "code --incident! --name! --location --notes",
    ),
    (
        "post-list",
        "list command posts",
        h.cmd_post_list,
        "--status:COMMAND_POST_STATUSES --incident",
    ),
    ("post-show", "show one command post", h.cmd_post_show, "code"),
    (
        "post-status",
        "activate or demobilize a post",
        h.cmd_post_status,
        "code status:COMMAND_POST_STATUSES",
    ),
    (
        "role-assign",
        "assign a command role",
        h.cmd_role_assign,
        "--post! --role!:COMMAND_ROLES --member --agency --notes",
    ),
    (
        "role-relieve",
        "relieve a command role holder",
        h.cmd_role_relieve,
        "--post! --role!:COMMAND_ROLES",
    ),
    ("role-list", "list command role holders", h.cmd_role_list, "--post! --include-relieved:flag"),
    (
        "period-add",
        "add an operational period",
        h.cmd_period_add,
        "--post! --starts-at! --ends-at!",
    ),
    (
        "period-status",
        "activate or close a period",
        h.cmd_period_status,
        "--post! --number!:int status:PERIOD_STATUSES",
    ),
    ("period-list", "list operational periods", h.cmd_period_list, "--post!"),
    (
        "objective-add",
        "add a period objective",
        h.cmd_objective_add,
        "--post! --period!:int --text! --priority:normal:OBJECTIVE_PRIORITIES",
    ),
    (
        "objective-status",
        "mark an objective met/dropped",
        h.cmd_objective_status,
        "objective_id:int status:OBJECTIVE_STATUSES",
    ),
    (
        "objective-list",
        "list period objectives",
        h.cmd_objective_list,
        "--post! --period!:int --status:OBJECTIVE_STATUSES",
    ),
    (
        "order-add",
        "request a resource",
        h.cmd_order_add,
        "code --post! --kind!:RESOURCE_KINDS --description! --quantity:int=1 "
        "--priority:normal:OBJECTIVE_PRIORITIES --needed-by --notes",
    ),
    (
        "order-advance",
        "move a resource order",
        h.cmd_order_advance,
        "code status:RESOURCE_ORDER_STATUSES",
    ),
    (
        "order-list",
        "list resource orders",
        h.cmd_order_list,
        "--post --status:RESOURCE_ORDER_STATUSES --kind:RESOURCE_KINDS",
    ),
    ("summary", "command summary", h.cmd_command_summary, ""),
)

add_command_commands = spec_adder(
    "command",
    "incident command posts, roles, and orders",
    _LEAVES,
    vocab,
)
