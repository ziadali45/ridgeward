"""Forecast reports: what is current, what is stale, what the public reads.

Every report takes an explicit ``at`` moment (defaulting to now) so a
duty officer can ask what the public was told last Tuesday and get
the same answer the archive gives. A region with no live bulletin is
stale, and staleness is a negative answer, never a quiet empty list.
"""

from __future__ import annotations

import sqlite3

from ridgeward import forecast, forecast_content, forecast_regions, timeutil, vocab


def _moment(at: str | None) -> str:
    if at is None:
        return timeutil.now_stamp()
    return timeutil.format_datetime(timeutil.parse_datetime(at, "at"))


def _current_row(conn: sqlite3.Connection, region_id: object, moment: str) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute(
        "SELECT code FROM forecast_bulletins WHERE region_id = ? "
        "AND status = 'published' AND valid_from <= ? AND valid_until > ? "
        "ORDER BY valid_from DESC LIMIT 1",
        (region_id, moment, moment),
    ).fetchone()
    return row


def _last_published(conn: sqlite3.Connection, region_id: object) -> dict[str, object] | None:
    row = conn.execute(
        "SELECT code, status, valid_from, valid_until FROM forecast_bulletins "
        "WHERE region_id = ? AND status IN ('published', 'expired', 'superseded') "
        "ORDER BY valid_until DESC LIMIT 1",
        (region_id,),
    ).fetchone()
    if row is None:
        return None
    return {
        "code": row["code"],
        "status": row["status"],
        "valid_from": row["valid_from"],
        "valid_until": row["valid_until"],
    }


def _live_code(
    conn: sqlite3.Connection, region_code: str, at: str | None
) -> tuple[dict[str, object], str, str | None]:
    """Resolve region and moment once for the per-region reports."""
    moment = _moment(at)
    region = forecast_regions.get_region(conn, region_code)
    row = _current_row(conn, region["id"], moment)
    return region, moment, str(row["code"]) if row is not None else None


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
        }
    detail = forecast_content.bulletin_detail(conn, live_code)
    return {
        "region": region["code"],
        "region_name": region["name"],
        "region_status": region["status"],
        "at": moment,
        "stale": False,
        "current": detail,
        "last_published": _last_published(conn, region["id"]),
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
        if live is not None:
            bulletin = forecast.get_bulletin(conn, str(live["code"]))
            bulletin_code = bulletin["code"]
            overall = bulletin["overall_danger"]
            for rating in forecast_content.list_ratings(conn, bulletin["id"]):
                bands[str(rating["band"])] = rating["level"]
        rows.append(
            {
                "region": region["code"],
                "region_name": region["name"],
                "region_status": region["status"],
                "bulletin": bulletin_code,
                "bands": bands,
                "overall_danger": overall,
                "danger_label": forecast.danger_label(overall),
                "stale": live is None,
            }
        )
    stale_active = [
        str(row["region"]) for row in rows if row["stale"] and row["region_status"] == "active"
    ]
    return {"at": moment, "regions": rows, "stale_active_regions": stale_active}


def stale_regions(conn: sqlite3.Connection, *, at: str | None = None) -> dict[str, object]:
    """Active regions with no live bulletin; suspended ones are exempt."""
    moment = _moment(at)
    stale: list[dict[str, object]] = []
    for region in forecast_regions.list_regions(conn, status="active"):
        if _current_row(conn, region["id"], moment) is None:
            stale.append(
                {
                    "region": region["code"],
                    "region_name": region["name"],
                    "last_published": _last_published(conn, region["id"]),
                }
            )
    return {"at": moment, "stale_regions": stale, "count": len(stale)}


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
    }
