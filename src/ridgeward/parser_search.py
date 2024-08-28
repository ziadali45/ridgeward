"""Argument definitions for search operations, areas, and clues.

Split from ``parser_mountain``, which keeps avalanche and
lift commands. A search operation is planned under a lead,
divided into areas, and worked through clues, so its flags
group apart from the mountain register commands.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_mountain, vocab


def add_search_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    search = sub.add_parser("search", help="search operations, areas, and clues")
    search_sub = search.add_subparsers(dest="search_command", required=True)

    op_add = search_sub.add_parser("op-add", help="plan a search operation")
    op_add.add_argument("code")
    op_add.add_argument("--lead", required=True)
    op_add.add_argument("--incident")
    op_add.add_argument("--subject")
    op_add.add_argument("--notes")
    op_add.set_defaults(handler=handlers_mountain.cmd_search_op_add)

    op_list = search_sub.add_parser("op-list", help="list search operations")
    op_list.add_argument("--status", choices=vocab.SEARCH_STATUSES)
    op_list.set_defaults(handler=handlers_mountain.cmd_search_op_list)

    op_show = search_sub.add_parser("op-show", help="show one search operation")
    op_show.add_argument("code")
    op_show.set_defaults(handler=handlers_mountain.cmd_search_op_show)

    op_advance = search_sub.add_parser("op-advance", help="move a search operation")
    op_advance.add_argument("code")
    op_advance.add_argument("status", choices=vocab.SEARCH_STATUSES)
    op_advance.add_argument("--at")
    op_advance.add_argument("--note")
    op_advance.set_defaults(handler=handlers_mountain.cmd_search_op_advance)

    area_add = search_sub.add_parser("area-add", help="add a search area")
    area_add.add_argument("code")
    area_add.add_argument("--operation", required=True)
    area_add.add_argument("--name", required=True)
    area_add.add_argument("--zone")
    area_add.add_argument("--method", default="grid", choices=vocab.SEARCH_METHODS)
    area_add.add_argument("--priority", type=int, default=3)
    area_add.add_argument("--probability", type=int, default=0)
    area_add.add_argument("--notes")
    area_add.set_defaults(handler=handlers_mountain.cmd_search_area_add)

    area_list = search_sub.add_parser("area-list", help="list search areas")
    area_list.add_argument("--operation")
    area_list.add_argument("--status", choices=vocab.SEARCH_AREA_STATUSES)
    area_list.set_defaults(handler=handlers_mountain.cmd_search_area_list)

    area_assign = search_sub.add_parser("area-assign", help="assign a team to an area")
    area_assign.add_argument("area")
    area_assign.add_argument("team")
    area_assign.set_defaults(handler=handlers_mountain.cmd_search_area_assign)

    area_advance = search_sub.add_parser("area-advance", help="move a search area")
    area_advance.add_argument("code")
    area_advance.add_argument("status", choices=vocab.SEARCH_AREA_STATUSES)
    area_advance.add_argument("--coverage", type=int)
    area_advance.add_argument("--note")
    area_advance.set_defaults(handler=handlers_mountain.cmd_search_area_advance)

    clue_add = search_sub.add_parser("clue-add", help="log a search clue")
    clue_add.add_argument("--operation", required=True)
    clue_add.add_argument("--kind", required=True, choices=vocab.CLUE_KINDS)
    clue_add.add_argument("--description", required=True)
    clue_add.add_argument("--area")
    clue_add.add_argument("--significance", default="low", choices=vocab.CLUE_SIGNIFICANCE)
    clue_add.add_argument("--found-at")
    clue_add.add_argument("--location")
    clue_add.add_argument("--reported-by")
    clue_add.add_argument("--verified", action="store_true")
    clue_add.set_defaults(handler=handlers_mountain.cmd_search_clue_add)

    clue_list = search_sub.add_parser("clue-list", help="list clues for an operation")
    clue_list.add_argument("operation")
    clue_list.add_argument("--significance", choices=vocab.CLUE_SIGNIFICANCE)
    clue_list.set_defaults(handler=handlers_mountain.cmd_search_clue_list)

    summary = search_sub.add_parser("summary", help="weighted coverage summary")
    summary.add_argument("operation")
    summary.set_defaults(handler=handlers_mountain.cmd_search_summary)

    gaps = search_sub.add_parser("gaps", help="remaining probability and attention items")
    gaps.add_argument("operation")
    gaps.set_defaults(handler=handlers_mountain.cmd_search_gaps)
