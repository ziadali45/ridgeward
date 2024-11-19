"""Handlers for avalanche forecast regions, bulletins, and reports.

Declared as data through the shared handler factories; only the
current-bulletin answer, which branches on the public summary, stays
explicit.
"""

from __future__ import annotations

import argparse

from ridgeward import (
    forecast,
    forecast_content,
    forecast_create,
    forecast_danger_trends,
    forecast_editing,
    forecast_evidence,
    forecast_problem_content,
    forecast_problems,
    forecast_publish,
    forecast_regions,
    forecast_reports,
    forecast_retire,
    forecast_trends,
)
from ridgeward import handlers_common as hc
from ridgeward.config import Settings
from ridgeward.store import Store

cmd_region_add = hc.write(forecast_regions.create_region, "code name", hc.ZONE, hc.NOTES)
cmd_region_list = hc.read(forecast_regions.list_regions, "status")
cmd_region_status = hc.write(forecast_regions.set_region_status, positional="code status")
cmd_bulletin_add = hc.write(
    forecast_create.create_bulletin,
    "code",
    ("region_code", "region"),
    ("author_code", "author"),
    "valid_from valid_until headline summary",
    ("no_problem_statement", "no_problem"),
    hc.NOTES,
    "clone_from",
)
cmd_bulletin_list = hc.read(forecast.list_bulletins, ("region_code", "region"), "status")
cmd_bulletin_show = hc.read(forecast_evidence.bulletin_detail, positional="code")
cmd_bulletin_update = hc.write(
    forecast_editing.update_bulletin,
    "headline summary",
    ("no_problem_statement", "no_problem"),
    "valid_from valid_until",
    ("author_code", "author"),
    positional="code",
)
cmd_bulletin_advance = hc.write(forecast_editing.advance_bulletin, positional="code status")
cmd_bulletin_publish = hc.write(forecast_publish.publish_bulletin, positional="code reviewer")
cmd_bulletin_supersede = hc.write(
    forecast_retire.supersede_bulletin,
    positional="code with_bulletin reviewer",
)
cmd_rating_set = hc.write(
    forecast_content.set_rating,
    "band level trend",
    hc.blank("rationale"),
    positional="code",
)
cmd_problem_add = hc.write(
    forecast_problem_content.add_problem,
    ("problem_type", "type"),
    "aspects elevation_min_m elevation_max_m likelihood",
    ("destructive_size", "size"),
    ("travel_advice", "advice"),
    positional="code",
)
cmd_problem_remove = hc.write(forecast_problem_content.remove_problem, positional="code problem_id")
cmd_evidence_add = hc.write(
    forecast_evidence.add_evidence,
    "kind summary observed_at",
    hc.blank("source"),
    positional="code",
)
cmd_forecast_matrix = hc.read(forecast_reports.danger_matrix, "at")
cmd_problem_summary = hc.read(forecast_problems.problem_summary, "at")
cmd_forecast_stale = hc.read(
    forecast_problems.stale_regions,
    "at",
    negative=hc.key_negative("count"),
)
cmd_forecast_diff = hc.read(forecast_evidence.diff_bulletins, positional="old new")
cmd_forecast_expire = hc.write(
    forecast_retire.expire_bulletins,
    "at",
    negative=hc.key_negative("count"),
)
cmd_problem_trends = hc.read(forecast_trends.problem_trends, "at days", ("region_code", "region"))
cmd_danger_trends = hc.read(
    forecast_danger_trends.danger_trends,
    "at days",
    ("region_code", "region"),
)


def cmd_forecast_current(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    if args.public:
        summary = forecast_reports.public_summary(store.conn, args.region, at=args.at)
        return summary, 1 if summary["stale"] else 0
    answer = forecast_reports.current_bulletin(store.conn, args.region, at=args.at)
    return answer, 1 if answer["stale"] else 0
