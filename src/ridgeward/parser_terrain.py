"""Argument definitions for the boundary and terrain-park group."""

from __future__ import annotations

import argparse
from typing import Any

from ridgeward import handlers_terrain, vocab_terrain

# One row per leaf: name, help, handler, then argument specs. An
# argument spec is (flags, kwargs) exactly as add_argument takes them,
# so the whole group stays data instead of repeated parser plumbing.
_Arg = tuple[tuple[str, ...], dict[str, Any]]
_Leaf = tuple[str, str, Any, tuple[_Arg, ...]]


def _req(*flags: str, **kwargs: Any) -> _Arg:
    return flags, {**kwargs, "required": True}


def _opt(*flags: str, **kwargs: Any) -> _Arg:
    return flags, kwargs


_CODE: _Arg = (("code",), {})
_AS_OF = _opt("--as-of")
_SEARCH = _opt("--search")
_NOTES = _opt("--notes")
_OVERDUE = _opt("--overdue-only", action="store_true")
_ZONE_REQ = _req("--zone")
_ZONE_OPT = _opt("--zone")

_LEAVES: tuple[_Leaf, ...] = (
    (
        "segment-add",
        "register a boundary segment in a zone",
        handlers_terrain.cmd_segment_add,
        (
            _CODE,
            _ZONE_REQ,
            _req("--name"),
            _req("--kind", choices=vocab_terrain.SEGMENT_KINDS),
            _req("--length-m", type=int),
            _opt(
                "--check-interval-days",
                type=int,
                default=vocab_terrain.DEFAULT_CHECK_INTERVAL_DAYS,
            ),
            _opt("--installed-on"),
            _NOTES,
        ),
    ),
    (
        "segment-list",
        "list boundary segments with check due state",
        handlers_terrain.cmd_segment_list,
        (
            _opt("--status", choices=vocab_terrain.SEGMENT_STATUSES),
            _opt("--kind", choices=vocab_terrain.SEGMENT_KINDS),
            _ZONE_OPT,
            _OVERDUE,
            _AS_OF,
            _SEARCH,
        ),
    ),
    (
        "segment-show",
        "one segment with its checks and repairs",
        handlers_terrain.cmd_segment_show,
        (_CODE, _AS_OF),
    ),
    (
        "segment-status",
        "close a segment or reopen it into needs_repair",
        handlers_terrain.cmd_segment_status,
        (_CODE, (("status",), {"choices": vocab_terrain.SEGMENT_STATUSES})),
    ),
    (
        "check-record",
        "record a boundary check; fail drops the segment to needs_repair",
        handlers_terrain.cmd_check_record,
        (
            _req("--segment"),
            _req("--member"),
            _req("--result", choices=vocab_terrain.CHECK_RESULTS),
            _opt("--checked-at"),
            _opt("--condition-notes"),
        ),
    ),
    (
        "check-list",
        "check history for one segment",
        handlers_terrain.cmd_check_list,
        ((("segment",), {}),),
    ),
    (
        "checks-overdue",
        "segments past their check due date; exits 1 when any",
        handlers_terrain.cmd_checks_overdue,
        (_AS_OF,),
    ),
    (
        "repair-add",
        "raise a repair task against a segment",
        handlers_terrain.cmd_repair_add,
        (
            _CODE,
            _req("--segment"),
            _req("--title"),
            _opt("--assigned"),
            _opt("--priority", default="normal", choices=vocab_terrain.REPAIR_PRIORITIES),
            _opt("--opened-on"),
            _opt("--due-on"),
            _NOTES,
        ),
    ),
    (
        "repair-list",
        "list repair tasks; overdue-only exits 1 when any are late",
        handlers_terrain.cmd_repair_list,
        (
            _opt("--status", choices=vocab_terrain.REPAIR_STATUSES),
            _opt("--priority", choices=vocab_terrain.REPAIR_PRIORITIES),
            _opt("--segment"),
            _opt("--assigned"),
            _OVERDUE,
            _AS_OF,
            _SEARCH,
        ),
    ),
    (
        "repair-advance",
        "move a repair; done needs a passing recheck",
        handlers_terrain.cmd_repair_advance,
        (_CODE, (("status",), {"choices": vocab_terrain.REPAIR_STATUSES}), _opt("--on")),
    ),
    (
        "feature-add",
        "register a terrain-park feature",
        handlers_terrain.cmd_feature_add,
        (
            _CODE,
            _ZONE_REQ,
            _req("--name"),
            _req("--kind", choices=vocab_terrain.FEATURE_KINDS),
            _req("--size-m", type=int),
            _opt("--difficulty", default="medium", choices=vocab_terrain.FEATURE_DIFFICULTIES),
            _opt("--built-on"),
            _NOTES,
        ),
    ),
    (
        "feature-list",
        "list terrain-park features with inspection due state",
        handlers_terrain.cmd_feature_list,
        (
            _opt("--status", choices=vocab_terrain.FEATURE_STATUSES),
            _opt("--kind", choices=vocab_terrain.FEATURE_KINDS),
            _opt("--difficulty", choices=vocab_terrain.FEATURE_DIFFICULTIES),
            _ZONE_OPT,
            _OVERDUE,
            _AS_OF,
            _SEARCH,
        ),
    ),
    (
        "feature-show",
        "one feature with its inspections and closures",
        handlers_terrain.cmd_feature_show,
        (_CODE, _AS_OF),
    ),
    (
        "feature-status",
        "move a feature through its status transitions",
        handlers_terrain.cmd_feature_status,
        (_CODE, (("status",), {"choices": vocab_terrain.FEATURE_STATUSES})),
    ),
    (
        "inspection-record",
        "record a feature inspection; fail closes the feature",
        handlers_terrain.cmd_inspection_record,
        (
            _req("--feature"),
            _req("--member"),
            _req("--result", choices=vocab_terrain.INSPECTION_RESULTS),
            _opt("--inspected-at"),
            _opt(
                "--landing-condition",
                default="good",
                choices=vocab_terrain.LANDING_CONDITIONS,
            ),
            _NOTES,
        ),
    ),
    (
        "inspection-list",
        "inspection history for one feature",
        handlers_terrain.cmd_inspection_list,
        ((("feature",), {}),),
    ),
    (
        "inspections-due",
        "features past their inspection interval; exits 1 when any",
        handlers_terrain.cmd_inspections_due,
        (_AS_OF,),
    ),
    (
        "closure-add",
        "schedule a feature maintenance closure",
        handlers_terrain.cmd_closure_add,
        (
            _CODE,
            _req("--feature"),
            _req("--starts-on"),
            _req("--ends-on"),
            _req("--reason"),
            _NOTES,
        ),
    ),
    (
        "closure-list",
        "list feature maintenance closures",
        handlers_terrain.cmd_closure_list,
        (
            _opt("--status", choices=vocab_terrain.CLOSURE_STATUSES),
            _opt("--feature"),
            _SEARCH,
        ),
    ),
    (
        "closure-advance",
        "activate, complete, or cancel a closure",
        handlers_terrain.cmd_closure_advance,
        (_CODE, (("status",), {"choices": vocab_terrain.CLOSURE_STATUSES})),
    ),
    (
        "summary",
        "terrain counts and overdue totals",
        handlers_terrain.cmd_summary,
        (_AS_OF,),
    ),
    (
        "readiness",
        "per-zone boundary and park readiness; exits 1 when blocked",
        handlers_terrain.cmd_readiness,
        (_AS_OF,),
    ),
)


def add_terrain_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    group = sub.add_parser("terrain", help="ski-area boundary segments and terrain-park features")
    g = group.add_subparsers(dest="terrain_command", required=True)
    for name, help_text, handler, arguments in _LEAVES:
        leaf = g.add_parser(name, help=help_text)
        for flags, kwargs in arguments:
            leaf.add_argument(*flags, **kwargs)
        leaf.set_defaults(handler=handler)
