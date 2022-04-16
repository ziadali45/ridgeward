"""Handlers for avalanche forecast regions, bulletins, and reports."""

from __future__ import annotations

import argparse

from ridgeward import (
    forecast,
    forecast_content,
    forecast_publish,
    forecast_regions,
    forecast_reports,
)
from ridgeward.config import Settings
from ridgeward.handlers_common import Result, actor
from ridgeward.store import Store


def cmd_region_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    region = forecast_regions.create_region(
        store,
        actor(settings),
        code=args.code,
        name=args.name,
        zone_code=args.zone,
        notes=args.notes or "",
    )
    return region, 0


def cmd_region_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return forecast_regions.list_regions(store.conn, status=args.status), 0


def cmd_region_status(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return forecast_regions.set_region_status(store, actor(settings), args.code, args.status), 0


def cmd_bulletin_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    bulletin = forecast.create_bulletin(
        store,
        actor(settings),
        code=args.code,
        region_code=args.region,
        author_code=args.author,
        valid_from=args.valid_from,
        valid_until=args.valid_until,
        headline=args.headline,
        summary=args.summary,
        no_problem_statement=args.no_problem,
        notes=args.notes or "",
        clone_from=args.clone_from,
    )
    return bulletin, 0


def cmd_bulletin_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rows = forecast.list_bulletins(store.conn, region_code=args.region, status=args.status)
    return rows, 0


def cmd_bulletin_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return forecast_content.bulletin_detail(store.conn, args.code), 0


def cmd_bulletin_update(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    bulletin = forecast.update_bulletin(
        store,
        actor(settings),
        args.code,
        headline=args.headline,
        summary=args.summary,
        no_problem_statement=args.no_problem,
        valid_from=args.valid_from,
        valid_until=args.valid_until,
        author_code=args.author,
    )
    return bulletin, 0


def cmd_bulletin_advance(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return forecast.advance_bulletin(store, actor(settings), args.code, args.status), 0


def cmd_bulletin_publish(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    published = forecast_publish.publish_bulletin(store, actor(settings), args.code, args.reviewer)
    return published, 0


def cmd_bulletin_supersede(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    replacement = forecast_publish.supersede_bulletin(
        store, actor(settings), args.code, args.with_bulletin, args.reviewer
    )
    return replacement, 0


def cmd_rating_set(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    rating = forecast_content.set_rating(
        store,
        actor(settings),
        args.code,
        band=args.band,
        level=args.level,
        trend=args.trend,
        rationale=args.rationale or "",
    )
    return rating, 0


def cmd_problem_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    problem = forecast_content.add_problem(
        store,
        actor(settings),
        args.code,
        problem_type=args.type,
        aspects=args.aspects,
        elevation_min_m=args.elevation_min_m,
        elevation_max_m=args.elevation_max_m,
        likelihood=args.likelihood,
        destructive_size=args.size,
        travel_advice=args.advice,
    )
    return problem, 0


def cmd_problem_remove(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    removed = forecast_content.remove_problem(store, actor(settings), args.code, args.problem_id)
    return removed, 0


def cmd_evidence_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    evidence = forecast_content.add_evidence(
        store,
        actor(settings),
        args.code,
        kind=args.kind,
        summary=args.summary,
        observed_at=args.observed_at,
        source=args.source or "",
    )
    return evidence, 0


def cmd_forecast_current(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    if args.public:
        summary = forecast_reports.public_summary(store.conn, args.region, at=args.at)
        return summary, 1 if summary["stale"] else 0
    answer = forecast_reports.current_bulletin(store.conn, args.region, at=args.at)
    return answer, 1 if answer["stale"] else 0


def cmd_forecast_matrix(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return forecast_reports.danger_matrix(store.conn, at=args.at), 0


def cmd_problem_summary(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return forecast_reports.problem_summary(store.conn, at=args.at), 0


def cmd_forecast_stale(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    report = forecast_reports.stale_regions(store.conn, at=args.at)
    return report, 1 if report["count"] else 0


def cmd_forecast_diff(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return forecast_content.diff_bulletins(store.conn, args.old, args.new), 0


def cmd_forecast_expire(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    result = forecast_publish.expire_bulletins(store, actor(settings), at=args.at)
    return result, 1 if result["count"] else 0
