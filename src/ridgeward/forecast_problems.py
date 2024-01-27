"""Forecast problem reports: stale regions and problem mix.

The negative answers: which active regions have no live bulletin at
the stated moment (with what was last published and how much of the
next 72 hours is covered), and how avalanche problems mix across
the live bulletins. Current, public, and danger-matrix reports stay
in ``forecast_reports``; both build on ``forecast_reports_common``.
"""

from __future__ import annotations

import sqlite3

from ridgeward import forecast_regions, vocab
from ridgeward.forecast_reports_common import (
    _coverage,
    _current_row,
    _last_published,
    _moment,
)


def stale_regions(conn: sqlite3.Connection, *, at: str | None = None) -> dict[str, object]:
    """Active regions with no live bulletin; suspended ones are exempt."""
    moment = _moment(at)
    stale: list[dict[str, object]] = []
    coverage: list[dict[str, object]] = []
    for region in forecast_regions.list_regions(conn, status="active"):
        coverage.append({"region": region["code"], **_coverage(conn, region["id"], moment)})
        if _current_row(conn, region["id"], moment) is None:
            stale.append(
                {
                    "region": region["code"],
                    "region_name": region["name"],
                    "last_published": _last_published(conn, region["id"]),
                }
            )
    return {"at": moment, "stale_regions": stale, "count": len(stale), "coverage": coverage}


def problem_summary(conn: sqlite3.Connection, *, at: str | None = None) -> dict[str, object]:
    """Problem mix across every live bulletin, for the morning briefing."""
    moment = _moment(at)
    by_type = conn.execute(
        "SELECT p.problem_type AS problem_type, COUNT(*) AS n, "
        "COUNT(DISTINCT b.region_id) AS regions, MAX(p.destructive_size) AS max_size "
        "FROM forecast_problems p JOIN forecast_bulletins b ON b.id = p.bulletin_id "
        "WHERE b.status = 'published' AND b.valid_from <= ? AND b.valid_until > ? "
        "GROUP BY p.problem_type ORDER BY n DESC, p.problem_type",
        (moment, moment),
    ).fetchall()
    by_likelihood = conn.execute(
        "SELECT p.likelihood AS likelihood, COUNT(*) AS n "
        "FROM forecast_problems p JOIN forecast_bulletins b ON b.id = p.bulletin_id "
        "WHERE b.status = 'published' AND b.valid_from <= ? AND b.valid_until > ? "
        "GROUP BY p.likelihood ORDER BY n DESC, p.likelihood",
        (moment, moment),
    ).fetchall()
    aspect_rows = conn.execute(
        "SELECT p.aspects AS aspects, p.elevation_min_m AS low, "
        "p.elevation_max_m AS high FROM forecast_problems p "
        "JOIN forecast_bulletins b ON b.id = p.bulletin_id "
        "WHERE b.status = 'published' AND b.valid_from <= ? AND b.valid_until > ?",
        (moment, moment),
    ).fetchall()
    aspect_counts: dict[str, int] = {}
    for aspect_row in aspect_rows:
        for aspect in str(aspect_row["aspects"]).split(","):
            aspect_counts[aspect] = aspect_counts.get(aspect, 0) + 1
    elevation_span = None
    if aspect_rows:
        elevation_span = {
            "min_m": min(int(row["low"]) for row in aspect_rows),
            "max_m": max(int(row["high"]) for row in aspect_rows),
        }
    live = conn.execute(
        "SELECT COUNT(*) AS bulletins, COUNT(DISTINCT region_id) AS regions "
        "FROM forecast_bulletins WHERE status = 'published' "
        "AND valid_from <= ? AND valid_until > ?",
        (moment, moment),
    ).fetchone()
    return {
        "at": moment,
        "live_bulletins": int(live["bulletins"]),
        "regions_covered": int(live["regions"]),
        "total_problems": sum(int(row["n"]) for row in by_type),
        "by_type": {
            row["problem_type"]: {
                "count": int(row["n"]),
                "regions": int(row["regions"]),
                "max_destructive_size": int(row["max_size"]),
            }
            for row in by_type
        },
        "by_likelihood": {row["likelihood"]: int(row["n"]) for row in by_likelihood},
        "by_aspect": {
            aspect: aspect_counts[aspect]
            for aspect in vocab.COMPASS_ASPECTS
            if aspect in aspect_counts
        },
        "elevation_span_m": elevation_span,
    }
