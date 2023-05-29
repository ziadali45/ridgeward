"""Argument definitions for the avalanche forecast command group."""

from __future__ import annotations

import argparse

from ridgeward import handlers_forecast, vocab


def add_forecast_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    group = sub.add_parser("forecast", help="avalanche forecast bulletins and danger ratings")
    g = group.add_subparsers(dest="forecast_command", required=True)

    region_add = g.add_parser("region-add", help="add a forecast region")
    region_add.add_argument("code")
    region_add.add_argument("--name", required=True)
    region_add.add_argument("--zone")
    region_add.add_argument("--notes")
    region_add.set_defaults(handler=handlers_forecast.cmd_region_add)

    region_list = g.add_parser("region-list", help="list forecast regions")
    region_list.add_argument("--status", choices=vocab.FORECAST_REGION_STATUSES)
    region_list.set_defaults(handler=handlers_forecast.cmd_region_list)

    region_status = g.add_parser("region-status", help="activate or suspend a region")
    region_status.add_argument("code")
    region_status.add_argument("status", choices=vocab.FORECAST_REGION_STATUSES)
    region_status.set_defaults(handler=handlers_forecast.cmd_region_status)

    bulletin_add = g.add_parser("add", help="draft a forecast bulletin")
    bulletin_add.add_argument("code")
    bulletin_add.add_argument("--region", required=True)
    bulletin_add.add_argument("--author", required=True)
    bulletin_add.add_argument("--valid-from", required=True)
    bulletin_add.add_argument("--valid-until", required=True)
    bulletin_add.add_argument("--headline")
    bulletin_add.add_argument("--summary")
    bulletin_add.add_argument("--no-problem")
    bulletin_add.add_argument("--from", dest="clone_from")
    bulletin_add.add_argument("--notes")
    bulletin_add.set_defaults(handler=handlers_forecast.cmd_bulletin_add)

    bulletin_list = g.add_parser("list", help="list bulletins, newest window first")
    bulletin_list.add_argument("--region")
    bulletin_list.add_argument("--status", choices=vocab.BULLETIN_STATUSES)
    bulletin_list.set_defaults(handler=handlers_forecast.cmd_bulletin_list)

    bulletin_show = g.add_parser("show", help="one bulletin with ratings, problems, evidence")
    bulletin_show.add_argument("code")
    bulletin_show.set_defaults(handler=handlers_forecast.cmd_bulletin_show)

    bulletin_update = g.add_parser("update", help="edit a draft or in-review bulletin")
    bulletin_update.add_argument("code")
    bulletin_update.add_argument("--headline")
    bulletin_update.add_argument("--summary")
    bulletin_update.add_argument("--no-problem")
    bulletin_update.add_argument("--valid-from")
    bulletin_update.add_argument("--valid-until")
    bulletin_update.add_argument("--author")
    bulletin_update.set_defaults(handler=handlers_forecast.cmd_bulletin_update)

    bulletin_advance = g.add_parser("advance", help="submit, send back, withdraw, or expire")
    bulletin_advance.add_argument("code")
    bulletin_advance.add_argument("status", choices=vocab.BULLETIN_STATUSES)
    bulletin_advance.set_defaults(handler=handlers_forecast.cmd_bulletin_advance)

    bulletin_publish = g.add_parser("publish", help="publish after independent review")
    bulletin_publish.add_argument("code")
    bulletin_publish.add_argument("--reviewer", required=True)
    bulletin_publish.set_defaults(handler=handlers_forecast.cmd_bulletin_publish)

    bulletin_supersede = g.add_parser("supersede", help="replace a published bulletin")
    bulletin_supersede.add_argument("code")
    bulletin_supersede.add_argument("--with", dest="with_bulletin", required=True)
    bulletin_supersede.add_argument("--reviewer", required=True)
    bulletin_supersede.set_defaults(handler=handlers_forecast.cmd_bulletin_supersede)

    rating_set = g.add_parser("rating-set", help="rate danger for one elevation band")
    rating_set.add_argument("code")
    rating_set.add_argument("--band", required=True, choices=vocab.ELEVATION_BANDS)
    rating_set.add_argument("--level", type=int, required=True)
    rating_set.add_argument("--trend", default="steady", choices=vocab.DANGER_TRENDS)
    rating_set.add_argument("--rationale")
    rating_set.set_defaults(handler=handlers_forecast.cmd_rating_set)

    problem_add = g.add_parser("problem-add", help="name an avalanche problem")
    problem_add.add_argument("code")
    problem_add.add_argument("--type", required=True, choices=vocab.AVALANCHE_PROBLEM_TYPES)
    problem_add.add_argument("--aspects", required=True)
    problem_add.add_argument("--elevation-min-m", type=int, required=True)
    problem_add.add_argument("--elevation-max-m", type=int, required=True)
    problem_add.add_argument("--likelihood", required=True, choices=vocab.PROBLEM_LIKELIHOODS)
    problem_add.add_argument("--size", type=int, required=True)
    problem_add.add_argument("--advice", required=True)
    problem_add.set_defaults(handler=handlers_forecast.cmd_problem_add)

    problem_remove = g.add_parser("problem-remove", help="remove a named problem")
    problem_remove.add_argument("code")
    problem_remove.add_argument("problem_id", type=int)
    problem_remove.set_defaults(handler=handlers_forecast.cmd_problem_remove)

    evidence_add = g.add_parser("evidence-add", help="cite snowpack or weather evidence")
    evidence_add.add_argument("code")
    evidence_add.add_argument("--kind", required=True, choices=vocab.EVIDENCE_KINDS)
    evidence_add.add_argument("--summary", required=True)
    evidence_add.add_argument("--observed-at", required=True)
    evidence_add.add_argument("--source")
    evidence_add.set_defaults(handler=handlers_forecast.cmd_evidence_add)

    current = g.add_parser("current", help="live bulletin for a region; exits 1 when stale")
    current.add_argument("--region", required=True)
    current.add_argument("--at")
    current.add_argument("--public", action="store_true")
    current.set_defaults(handler=handlers_forecast.cmd_forecast_current)

    matrix = g.add_parser("matrix", help="region by elevation-band danger matrix")
    matrix.add_argument("--at")
    matrix.set_defaults(handler=handlers_forecast.cmd_forecast_matrix)

    problem_summary = g.add_parser("problem-summary", help="problem mix across live bulletins")
    problem_summary.add_argument("--at")
    problem_summary.set_defaults(handler=handlers_forecast.cmd_problem_summary)

    stale = g.add_parser("stale", help="active regions with no live bulletin; exits 1")
    stale.add_argument("--at")
    stale.set_defaults(handler=handlers_forecast.cmd_forecast_stale)

    diff = g.add_parser("diff", help="what changed between two bulletins")
    diff.add_argument("old")
    diff.add_argument("new")
    diff.set_defaults(handler=handlers_forecast.cmd_forecast_diff)

    expire = g.add_parser("expire", help="sweep published bulletins past validity to expired")
    expire.add_argument("--at")
    expire.set_defaults(handler=handlers_forecast.cmd_forecast_expire)

    trends = g.add_parser("problem-trends", help="problem mix trend over a window")
    trends.add_argument("--at")
    trends.add_argument("--days", type=int, default=30)
    trends.add_argument("--region")
    trends.set_defaults(handler=handlers_forecast.cmd_problem_trends)

    danger = g.add_parser("danger-trends", help="danger movement per band")
    danger.add_argument("--at")
    danger.add_argument("--days", type=int, default=30)
    danger.add_argument("--region")
    danger.set_defaults(handler=handlers_forecast.cmd_danger_trends)
