"""Argument definitions for avalanche control and materials."""

from __future__ import annotations

import argparse

from ridgeward import handlers_mountain, vocab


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
