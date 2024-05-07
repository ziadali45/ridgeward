"""Argument definitions for the boundary and terrain-park group.

Each leaf is one data row: name, help, handler, and an argument spec
string. In a spec, tokens are space-separated; ``--flag!`` is required,
``--flag:int`` is typed, ``--flag:default:CHOICES`` carries a default
and a vocab_terrain choice tuple, ``--flag:flag`` is a boolean switch,
and a bare token is a positional (``status:SEGMENT_STATUSES`` for a
choice positional).
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from typing import Any

from ridgeward import handlers_terrain as h
from ridgeward import vocab_terrain

Leaf = tuple[str, str, Any, str]

_LEAVES: tuple[Leaf, ...] = (
    (
        "segment-add",
        "register a boundary segment in a zone",
        h.cmd_segment_add,
        "code --zone! --name! --kind!:SEGMENT_KINDS --length-m!:int "
        "--check-interval-days:int=7 --installed-on --notes",
    ),
    (
        "segment-list",
        "list boundary segments with check due state",
        h.cmd_segment_list,
        "--status:SEGMENT_STATUSES --kind:SEGMENT_KINDS --zone --overdue-only:flag "
        "--as-of --search",
    ),
    ("segment-show", "one segment with its checks and repairs", h.cmd_segment_show, "code --as-of"),
    (
        "segment-status",
        "close a segment or reopen it into needs_repair",
        h.cmd_segment_status,
        "code status:SEGMENT_STATUSES",
    ),
    (
        "check-record",
        "record a boundary check; fail drops the segment to needs_repair",
        h.cmd_check_record,
        "--segment! --member! --result!:CHECK_RESULTS --checked-at --condition-notes",
    ),
    ("check-list", "check history for one segment", h.cmd_check_list, "segment"),
    (
        "checks-overdue",
        "segments past their check due date; exits 1 when any",
        h.cmd_checks_overdue,
        "--as-of",
    ),
    (
        "repair-add",
        "raise a repair task against a segment",
        h.cmd_repair_add,
        "code --segment! --title! --assigned --priority:normal:REPAIR_PRIORITIES "
        "--opened-on --due-on --notes",
    ),
    (
        "repair-list",
        "list repair tasks; overdue-only exits 1 when any are late",
        h.cmd_repair_list,
        "--status:REPAIR_STATUSES --priority:REPAIR_PRIORITIES --segment --assigned "
        "--overdue-only:flag --as-of --search",
    ),
    (
        "repair-advance",
        "move a repair; done needs a passing recheck",
        h.cmd_repair_advance,
        "code status:REPAIR_STATUSES --on",
    ),
    (
        "feature-add",
        "register a terrain-park feature",
        h.cmd_feature_add,
        "code --zone! --name! --kind!:FEATURE_KINDS --size-m!:int "
        "--difficulty:medium:FEATURE_DIFFICULTIES --built-on --notes",
    ),
    (
        "feature-list",
        "list terrain-park features with inspection due state",
        h.cmd_feature_list,
        "--status:FEATURE_STATUSES --kind:FEATURE_KINDS "
        "--difficulty:FEATURE_DIFFICULTIES --zone --overdue-only:flag --as-of --search",
    ),
    (
        "feature-show",
        "one feature with its inspections and closures",
        h.cmd_feature_show,
        "code --as-of",
    ),
    (
        "feature-status",
        "move a feature through its status transitions",
        h.cmd_feature_status,
        "code status:FEATURE_STATUSES",
    ),
    (
        "inspection-record",
        "record a feature inspection; fail closes the feature",
        h.cmd_inspection_record,
        "--feature! --member! --result!:INSPECTION_RESULTS --inspected-at "
        "--landing-condition:good:LANDING_CONDITIONS --notes",
    ),
    ("inspection-list", "inspection history for one feature", h.cmd_inspection_list, "feature"),
    (
        "inspections-due",
        "features past their inspection interval; exits 1 when any",
        h.cmd_inspections_due,
        "--as-of",
    ),
    (
        "closure-add",
        "schedule a feature maintenance closure",
        h.cmd_closure_add,
        "code --feature! --starts-on! --ends-on! --reason! --notes",
    ),
    (
        "closure-list",
        "list feature maintenance closures",
        h.cmd_closure_list,
        "--status:CLOSURE_STATUSES --feature --search",
    ),
    (
        "closure-advance",
        "activate, complete, or cancel a closure",
        h.cmd_closure_advance,
        "code status:CLOSURE_STATUSES",
    ),
    ("summary", "terrain counts and overdue totals", h.cmd_summary, "--as-of"),
    (
        "readiness",
        "per-zone boundary and park readiness; exits 1 when blocked",
        h.cmd_readiness,
        "--as-of",
    ),
    (
        "segment-update",
        "correct segment name, length, interval, or notes",
        h.cmd_segment_update,
        "code --name --length-m:int --check-interval-days:int --notes",
    ),
    (
        "feature-update",
        "correct feature name, size, difficulty, or notes",
        h.cmd_feature_update,
        "code --name --size-m:int --difficulty:FEATURE_DIFFICULTIES --notes",
    ),
    ("repair-show", "one repair task", h.cmd_repair_show, "code"),
    (
        "repair-assign",
        "hand an open repair to an active member",
        h.cmd_repair_assign,
        "code --assigned!",
    ),
    ("closure-show", "one maintenance closure", h.cmd_closure_show, "code"),
    ("closure-sync", "activate and complete closures due on a day", h.cmd_closure_sync, "--on"),
    (
        "sweep",
        "morning work list of overdue terrain items; exits 1 when any",
        h.cmd_sweep,
        "--as-of",
    ),
    (
        "workload",
        "terrain checks, inspections, and open repairs per member",
        h.cmd_workload,
        "--as-of --days:int=30",
    ),
    (
        "closure-history",
        "feature closure days and overdue active closures; exits 1 when overdue",
        h.cmd_closure_history,
        "--as-of",
    ),
)


def add_spec_argument(leaf: argparse.ArgumentParser, token: str, vocab: Any) -> None:
    """One spec token as an argument; choice names resolve in ``vocab``.

    Shared with the snowmaking parser so the spec language has one
    implementation instead of a copy per command group.
    """
    name, _, rest = token.partition(":")
    required = name.endswith("!")
    name = name.rstrip("!")
    kwargs: dict[str, Any] = {}
    if required and name.startswith("--"):
        kwargs["required"] = True
    for part in rest.split(":") if rest else ():
        if part == "int" or part.startswith("int="):
            kwargs["type"] = int
            if "=" in part:
                kwargs["default"] = int(part.split("=", 1)[1])
        elif part == "flag":
            kwargs["action"] = "store_true"
        elif part.isupper():
            kwargs["choices"] = getattr(vocab, part)
        else:
            kwargs["default"] = part
    leaf.add_argument(name, **kwargs)


def add_spec_leaves(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
    leaves: tuple[Leaf, ...],
    vocab: Any,
) -> None:
    """Attach spec leaves to an existing subparsers action."""
    for leaf_name, leaf_help, handler, spec in leaves:
        leaf = sub.add_parser(leaf_name, help=leaf_help)
        for token in spec.split():
            add_spec_argument(leaf, token, vocab)
        leaf.set_defaults(handler=handler)


def spec_adder(
    name: str,
    help_text: str,
    leaves: tuple[Leaf, ...],
    vocab: Any,
) -> Callable[[argparse._SubParsersAction[argparse.ArgumentParser]], None]:
    """One spec group's adder, bound to its leaves and vocab.

    Every spec group states only its name, help, leaves, and
    vocab module; the dest is always ``<name>_command``, so
    that convention lives here instead of in every parser.
    """

    def add(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
        group = sub.add_parser(name, help=help_text)
        add_spec_leaves(group.add_subparsers(dest=f"{name}_command", required=True), leaves, vocab)

    return add


add_terrain_commands = spec_adder(
    "terrain",
    "ski-area boundary segments and terrain-park features",
    _LEAVES,
    vocab_terrain,
)
