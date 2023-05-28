"""Argument definitions for avalanche control and materials."""

from __future__ import annotations

import argparse

from ridgeward import handlers_mountain, parser_lifts, vocab


def add_avalanche_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    avalanche = sub.add_parser("avalanche", help="avalanche control paths, missions, materials")
    av_sub = avalanche.add_subparsers(dest="avalanche_command", required=True)

    path_add = av_sub.add_parser("path-add", help="add a control path")
    path_add.add_argument("code")
    path_add.add_argument("--zone", required=True)
    path_add.add_argument("--name", required=True)
    path_add.add_argument("--aspect")
    path_add.add_argument("--notes")
    path_add.set_defaults(handler=handlers_mountain.cmd_path_add)

    path_list = av_sub.add_parser("path-list", help="list control paths")
    path_list.add_argument("--status", choices=vocab.CONTROL_PATH_STATUSES)
    path_list.add_argument("--zone")
    path_list.set_defaults(handler=handlers_mountain.cmd_path_list)

    mission_add = av_sub.add_parser("mission-add", help="plan a control mission")
    mission_add.add_argument("code")
    mission_add.add_argument("--path", required=True)
    mission_add.add_argument("--lead", required=True)
    mission_add.add_argument("--method", required=True, choices=vocab.CONTROL_METHODS)
    mission_add.add_argument("--planned-at", required=True)
    mission_add.add_argument("--notes")
    mission_add.set_defaults(handler=handlers_mountain.cmd_mission_add)

    mission_list = av_sub.add_parser("mission-list", help="list control missions")
    mission_list.add_argument("--status", choices=vocab.MISSION_STATUSES)
    mission_list.add_argument("--path")
    mission_list.set_defaults(handler=handlers_mountain.cmd_mission_list)

    mission_show = av_sub.add_parser("mission-show", help="show one control mission")
    mission_show.add_argument("code")
    mission_show.set_defaults(handler=handlers_mountain.cmd_mission_show)

    mission_advance = av_sub.add_parser("mission-advance", help="move a mission")
    mission_advance.add_argument("code")
    mission_advance.add_argument("status", choices=vocab.MISSION_STATUSES)
    mission_advance.add_argument("--at")
    mission_advance.add_argument("--result", choices=vocab.MISSION_RESULTS)
    mission_advance.add_argument("--crown-depth-cm", type=int)
    mission_advance.add_argument("--release-width-m", type=int)
    mission_advance.add_argument("--note")
    mission_advance.set_defaults(handler=handlers_mountain.cmd_mission_advance)

    material_add = av_sub.add_parser("material-add", help="add a material stock item")
    material_add.add_argument("code")
    material_add.add_argument("--kind", required=True, choices=vocab.MATERIAL_KINDS)
    material_add.add_argument("--name", required=True)
    material_add.add_argument("--unit", default="each")
    material_add.add_argument("--quantity", type=int, default=0)
    material_add.add_argument("--storage-location")
    material_add.add_argument("--low-threshold", type=int, default=0)
    material_add.set_defaults(handler=handlers_mountain.cmd_material_add)

    material_list = av_sub.add_parser("material-list", help="list material stock")
    material_list.add_argument("--kind", choices=vocab.MATERIAL_KINDS)
    material_list.add_argument("--low-only", action="store_true")
    material_list.set_defaults(handler=handlers_mountain.cmd_material_list)

    material_move = av_sub.add_parser("material-move", help="record a stock movement")
    material_move.add_argument("stock")
    material_move.add_argument("movement", choices=vocab.MOVEMENT_KINDS)
    material_move.add_argument("--quantity", type=int, required=True)
    material_move.add_argument("--mission")
    material_move.add_argument("--moved-at")
    material_move.add_argument("--note")
    material_move.set_defaults(handler=handlers_mountain.cmd_material_move)

    movements = av_sub.add_parser("material-movements", help="list stock movements")
    movements.add_argument("stock")
    movements.add_argument("--limit", type=int, default=200)
    movements.set_defaults(handler=handlers_mountain.cmd_material_movements)

    summary = av_sub.add_parser("summary", help="avalanche control summary")
    summary.set_defaults(handler=handlers_mountain.cmd_avalanche_summary)

    history = av_sub.add_parser("path-history", help="control history per path")
    history.add_argument("--path")
    history.add_argument("--as-of")
    history.add_argument("--stale-after-days", type=int, default=14)
    history.set_defaults(handler=handlers_mountain.cmd_path_history)


def add_lift_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    lift = sub.add_parser("lift", help="lift evacuation, register, checks, operations")
    lift_sub = lift.add_subparsers(dest="lift_command", required=True)

    plan_add = lift_sub.add_parser("plan-add", help="add an evacuation plan for a lift")
    plan_add.add_argument("code")
    plan_add.add_argument("--zone", required=True)
    plan_add.add_argument("--name", required=True)
    plan_add.add_argument("--chairs", type=int, required=True)
    plan_add.add_argument("--seats-per-chair", type=int, default=4)
    plan_add.add_argument("--notes")
    plan_add.set_defaults(handler=handlers_mountain.cmd_evac_plan_add)

    plan_list = lift_sub.add_parser("plan-list", help="list evacuation plans")
    plan_list.add_argument("--status", choices=vocab.EVAC_PLAN_STATUSES)
    plan_list.set_defaults(handler=handlers_mountain.cmd_evac_plan_list)

    start = lift_sub.add_parser("start", help="start an evacuation event")
    start.add_argument("code")
    start.add_argument("--plan", required=True)
    start.add_argument("--lead", required=True)
    start.add_argument("--incident")
    start.add_argument("--started-at")
    start.add_argument("--notes")
    start.set_defaults(handler=handlers_mountain.cmd_evac_start)

    listing = lift_sub.add_parser("list", help="list evacuation events")
    listing.add_argument("--status", choices=vocab.EVAC_EVENT_STATUSES)
    listing.set_defaults(handler=handlers_mountain.cmd_evac_list)

    show = lift_sub.add_parser("show", help="show one evacuation event")
    show.add_argument("code")
    show.set_defaults(handler=handlers_mountain.cmd_evac_show)

    batch = lift_sub.add_parser("batch", help="account for one cleared chair")
    batch.add_argument("event")
    batch.add_argument("--chair", type=int, required=True)
    batch.add_argument("--evacuees", type=int, required=True)
    batch.add_argument("--lowered-at")
    batch.add_argument("--note")
    batch.set_defaults(handler=handlers_mountain.cmd_evac_batch)

    advance = lift_sub.add_parser("advance", help="complete or cancel an evacuation")
    advance.add_argument("code")
    advance.add_argument("status", choices=vocab.EVAC_EVENT_STATUSES)
    advance.add_argument("--at")
    advance.add_argument("--note")
    advance.set_defaults(handler=handlers_mountain.cmd_evac_advance)

    summary = lift_sub.add_parser("summary", help="evacuation summary")
    summary.set_defaults(handler=handlers_mountain.cmd_evac_summary)

    parser_lifts.add_lift_ops_leaves(lift_sub)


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
