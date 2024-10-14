"""Forecast trend reports over published bulletin history.

Live reports answer what the public reads now; trends answer how
the snowpack story has been moving. Only bulletins that reached
publication count (published, expired, superseded) -- a draft is
an opinion, not a forecast. Windows key on ``valid_from`` and
split at the midpoint so first-half versus second-half deltas
compare equal spans.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from ridgeward import forecast_regions, records, timeutil, validation, vocab

_PUBLISHED = "('published', 'expired', 'superseded')"


def _window(at: str | None, days: int) -> tuple[datetime, datetime, datetime]:
    span = validation.require_int(days, "days", minimum=1, maximum=365)
    end = timeutil.parse_datetime(at, "at") if at else timeutil.now_utc()
    start = end - timedelta(days=span)
    return start, start + timedelta(days=span) / 2, end


def _region_pk(conn: sqlite3.Connection, region_code: str | None) -> int | None:
    """The region primary key a trend report filters by, if named."""
    if not region_code:
        return None
    return int(str(forecast_regions.get_region(conn, region_code)["id"]))


def problem_trends(
    conn: sqlite3.Connection,
    *,
    at: str | None = None,
    days: int = 30,
    region_code: str | None = None,
) -> dict[str, object]:
    """Avalanche problem mix over a window, with half-on-half delta."""
    start, midpoint, end = _window(at, days)
    region_pk = _region_pk(conn, region_code)
    rows = conn.execute(
        "SELECT p.problem_type, p.likelihood, p.destructive_size, b.valid_from, "
        "b.region_id FROM forecast_problems p "
        "JOIN forecast_bulletins b ON b.id = p.bulletin_id "
        f"WHERE b.status IN {_PUBLISHED} AND b.valid_from >= ? AND b.valid_from < ? "
        "AND (? IS NULL OR b.region_id = ?) ORDER BY b.valid_from, p.id",
        (
            timeutil.format_datetime(start),
            timeutil.format_datetime(end),
            region_pk,
            region_pk,
        ),
    ).fetchall()
    bulletins = conn.execute(
        "SELECT COUNT(*) AS n FROM forecast_bulletins "
        f"WHERE status IN {_PUBLISHED} AND valid_from >= ? AND valid_from < ? "
        "AND (? IS NULL OR region_id = ?)",
        (timeutil.format_datetime(start), timeutil.format_datetime(end), region_pk, region_pk),
    ).fetchone()
    by_type: dict[str, dict[str, object]] = {}
    likelihoods: dict[str, int] = dict.fromkeys(vocab.PROBLEM_LIKELIHOODS, 0)
    for row in rows:
        entry = by_type.setdefault(
            str(row["problem_type"]),
            {
                "problem_type": row["problem_type"],
                "count": 0,
                "first_half": 0,
                "second_half": 0,
                "regions": set(),
                "max_destructive_size": 0,
            },
        )
        entry["count"] = int(str(entry["count"])) + 1
        half = (
            "first_half"
            if timeutil.parse_stored_datetime(str(row["valid_from"])) < midpoint
            else "second_half"
        )
        entry[half] = int(str(entry[half])) + 1
        records.set_value(entry["regions"], "regions").add(int(row["region_id"]))
        entry["max_destructive_size"] = max(
            int(str(entry["max_destructive_size"])), int(row["destructive_size"])
        )
        likelihoods[str(row["likelihood"])] += 1
    trends: list[dict[str, object]] = []
    for entry in by_type.values():
        regions = records.set_value(entry.pop("regions"), "regions")
        trends.append(
            {
                **entry,
                "regions": len(regions),
                "delta": int(str(entry["second_half"])) - int(str(entry["first_half"])),
            }
        )
    trends.sort(key=lambda item: (-int(str(item["count"])), str(item["problem_type"])))
    return {
        **_window_payload(start, midpoint, end, days, region_code),
        "bulletins": int(bulletins["n"]),
        "problems": len(rows),
        "by_type": trends,
        "rising_types": [t["problem_type"] for t in trends if int(str(t["delta"])) > 0],
        "falling_types": [t["problem_type"] for t in trends if int(str(t["delta"])) < 0],
        "by_likelihood": likelihoods,
    }


def danger_trends(
    conn: sqlite3.Connection,
    *,
    days: int = 30,
    at: str | None = None,
    region_code: str | None = None,
) -> dict[str, object]:
    """Danger-rating movement per elevation band over a window.

    Averages are hundredths of a level (``250`` is 2.50). A band
    counts as considerable-or-worse on a bulletin when its level
    is at least 3. Earliest and latest overall danger are the
    maximum band level of the first and last published bulletin
    in the window, so the headline movement is a real bulletin,
    not an average of averages.
    """
    start, midpoint, end = _window(at, days)
    region_pk = _region_pk(conn, region_code)
    rows = conn.execute(
        "SELECT r.band, r.level, r.trend, b.code AS bulletin_code, b.valid_from "
        "FROM forecast_ratings r JOIN forecast_bulletins b ON b.id = r.bulletin_id "
        f"WHERE b.status IN {_PUBLISHED} AND b.valid_from >= ? AND b.valid_from < ? "
        "AND (? IS NULL OR b.region_id = ?) ORDER BY b.valid_from, b.code, r.band",
        (timeutil.format_datetime(start), timeutil.format_datetime(end), region_pk, region_pk),
    ).fetchall()
    bands: dict[str, dict[str, object]] = {}
    for band in vocab.ELEVATION_BANDS:
        levels = [int(row["level"]) for row in rows if row["band"] == band]
        first = [
            int(row["level"])
            for row in rows
            if row["band"] == band
            and timeutil.parse_stored_datetime(str(row["valid_from"])) < midpoint
        ]
        second = [
            int(row["level"])
            for row in rows
            if row["band"] == band
            and timeutil.parse_stored_datetime(str(row["valid_from"])) >= midpoint
        ]
        bands[band] = {
            "ratings": len(levels),
            "avg_level_x100": round(100 * sum(levels) / len(levels)) if levels else None,
            "max_level": max(levels) if levels else None,
            "considerable_or_worse": sum(1 for level in levels if level >= 3),
            "rising": sum(1 for row in rows if row["band"] == band and row["trend"] == "rising"),
            "falling": sum(1 for row in rows if row["band"] == band and row["trend"] == "falling"),
            "first_half_avg_x100": round(100 * sum(first) / len(first)) if first else None,
            "second_half_avg_x100": round(100 * sum(second) / len(second)) if second else None,
        }
    overall: dict[str, int] = {}
    for row in rows:
        code = str(row["bulletin_code"])
        overall[code] = max(overall.get(code, 0), int(row["level"]))
    ordered = list(overall.values())
    return {
        **_window_payload(start, midpoint, end, days, region_code),
        "bulletins": len(ordered),
        "bands": bands,
        "earliest_overall_danger": ordered[0] if ordered else None,
        "latest_overall_danger": ordered[-1] if ordered else None,
        "overall_delta": (ordered[-1] - ordered[0]) if ordered else None,
        "peak_overall_danger": max(ordered) if ordered else None,
    }


def _window_payload(
    start: datetime,
    midpoint: datetime,
    end: datetime,
    days: int,
    region_code: str | None,
) -> dict[str, object]:
    """The window identity both trend reports carry."""
    return {
        "from_at": timeutil.format_datetime(start),
        "midpoint_at": timeutil.format_datetime(midpoint),
        "to_at": timeutil.format_datetime(end),
        "days": days,
        "region_code": region_code,
    }
