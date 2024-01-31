"""Forecast reports: what is current, what is stale, what the public reads.

Every report takes an explicit ``at`` moment (defaulting to now) so a
duty officer can ask what the public was told last Tuesday and get
the same answer the archive gives. A region with no live bulletin is
stale, and staleness is a negative answer, never a quiet empty list.
"""

from __future__ import annotations

import sqlite3

from ridgeward import (
    forecast,
    forecast_content,
    forecast_evidence,
    forecast_regions,
    vocab,
)
from ridgeward.forecast_reports_common import (
    _coverage,
    _current_row,
    _last_published,
    _live_code,
    _moment,
    _next_scheduled,
)


def current_bulletin(
    conn: sqlite3.Connection, region_code: str, *, at: str | None = None
) -> dict[str, object]:
    """The live bulletin for a region, or an explicit stale answer."""
    region, moment, live_code = _live_code(conn, region_code, at)
    if live_code is None:
        return {
            "region": region["code"],
            "region_name": region["name"],
            "region_status": region["status"],
            "at": moment,
            "stale": True,
            "current": None,
            "last_published": _last_published(conn, region["id"]),
            "coverage": _coverage(conn, region["id"], moment),
            "next_scheduled": _next_scheduled(conn, region["id"], moment),
        }
    detail = forecast_evidence.bulletin_detail(conn, live_code)
    return {
        "region": region["code"],
        "region_name": region["name"],
        "region_status": region["status"],
        "at": moment,
        "stale": False,
        "current": detail,
        "last_published": _last_published(conn, region["id"]),
        "coverage": _coverage(conn, region["id"], moment),
        "next_scheduled": _next_scheduled(conn, region["id"], moment),
    }


def public_summary(
    conn: sqlite3.Connection, region_code: str, *, at: str | None = None
) -> dict[str, object]:
    """Render-ready public wording: one headline, then the facts."""
    region, moment, live_code = _live_code(conn, region_code, at)
    if live_code is None:
        return {
            "region": region["code"],
            "region_name": region["name"],
            "at": moment,
            "stale": True,
            "headline": (
                f"No current avalanche bulletin for {region['name']}; "
                "treat unrated terrain as unassessed."
            ),
            "overall_danger": None,
            "danger_label": None,
            "bands": {},
            "problems": [],
            "travel_advice": [],
        }
    detail = forecast.get_bulletin(conn, live_code)
    ratings = forecast_content.list_ratings(conn, detail["id"])
    problems = forecast_content.list_problems(conn, detail["id"])
    label = str(detail["danger_label"]).capitalize()
    headline = (
        f"{detail['region_name']}: {label} ({detail['overall_danger']}/5) avalanche "
        f"danger until {detail['valid_until']}. {detail['headline']}"
    )
    return {
        "region": region["code"],
        "region_name": region["name"],
        "at": moment,
        "stale": False,
        "bulletin": detail["code"],
        "headline": headline,
        "summary": detail["summary"],
        "overall_danger": detail["overall_danger"],
        "danger_label": detail["danger_label"],
        "bands": {
            str(rating["band"]): {
                "level": rating["level"],
                "label": rating["label"],
                "trend": rating["trend"],
            }
            for rating in ratings
        },
        "problems": [
            {
                "problem_type": problem["problem_type"],
                "aspects": problem["aspects"],
                "elevation_min_m": problem["elevation_min_m"],
                "elevation_max_m": problem["elevation_max_m"],
                "likelihood": problem["likelihood"],
                "destructive_size": problem["destructive_size"],
            }
            for problem in problems
        ],
        "travel_advice": [str(problem["travel_advice"]) for problem in problems],
        "rising_bands": [r["band"] for r in ratings if r["trend"] == "rising"],
        "unrated_bands": [
            band for band in vocab.ELEVATION_BANDS if band not in {str(r["band"]) for r in ratings}
        ],
        "evidence_count": len(forecast_evidence.list_evidence(conn, detail["id"])),
        "no_problem_statement": detail["no_problem_statement"],
        "valid_from": detail["valid_from"],
        "valid_until": detail["valid_until"],
        "author": detail["author_code"],
        "reviewer": detail["reviewer_code"],
    }


def danger_matrix(conn: sqlite3.Connection, *, at: str | None = None) -> dict[str, object]:
    """Region-by-band danger at a moment, stale regions shown as gaps."""
    moment = _moment(at)
    regions = forecast_regions.list_regions(conn)
    rows: list[dict[str, object]] = []
    for region in regions:
        live = _current_row(conn, region["id"], moment)
        bands: dict[str, object] = dict.fromkeys(vocab.ELEVATION_BANDS)
        overall: object = None
        bulletin_code: object = None
        rising: list[object] = []
        if live is not None:
            bulletin = forecast.get_bulletin(conn, str(live["code"]))
            bulletin_code = bulletin["code"]
            overall = bulletin["overall_danger"]
            for rating in forecast_content.list_ratings(conn, bulletin["id"]):
                bands[str(rating["band"])] = rating["level"]
                if rating["trend"] == "rising":
                    rising.append(rating["band"])
        rows.append(
            {
                "region": region["code"],
                "region_name": region["name"],
                "region_status": region["status"],
                "bulletin": bulletin_code,
                "bands": bands,
                "overall_danger": overall,
                "danger_label": forecast.danger_label(overall),
                "rising_bands": rising,
                "next_scheduled": _next_scheduled(conn, region["id"], moment),
                "stale": live is None,
            }
        )
    stale_active = [
        str(row["region"]) for row in rows if row["stale"] and row["region_status"] == "active"
    ]
    return {"at": moment, "regions": rows, "stale_active_regions": stale_active}
