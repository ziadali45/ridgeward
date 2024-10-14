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

PUBLISHED_STATUSES = "('published', 'expired', 'superseded')"


def trend_window(at: str | None, days: int) -> tuple[datetime, datetime, datetime]:
    span = validation.require_int(days, "days", minimum=1, maximum=365)
    end = timeutil.parse_datetime(at, "at") if at else timeutil.now_utc()
    start = end - timedelta(days=span)
    return start, start + timedelta(days=span) / 2, end


def trend_region_pk(conn: sqlite3.Connection, region_code: str | None) -> int | None:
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
    start, midpoint, end = trend_window(at, days)
    region_pk = trend_region_pk(conn, region_code)
    rows = conn.execute(
        "SELECT p.problem_type, p.likelihood, p.destructive_size, b.valid_from, "
        "b.region_id FROM forecast_problems p "
        "JOIN forecast_bulletins b ON b.id = p.bulletin_id "
        f"WHERE b.status IN {PUBLISHED_STATUSES} AND b.valid_from >= ? AND b.valid_from < ? "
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
        f"WHERE status IN {PUBLISHED_STATUSES} AND valid_from >= ? AND valid_from < ? "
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
        **window_payload(start, midpoint, end, days, region_code),
        "bulletins": int(bulletins["n"]),
        "problems": len(rows),
        "by_type": trends,
        "rising_types": [t["problem_type"] for t in trends if int(str(t["delta"])) > 0],
        "falling_types": [t["problem_type"] for t in trends if int(str(t["delta"])) < 0],
        "by_likelihood": likelihoods,
    }


def window_payload(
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
