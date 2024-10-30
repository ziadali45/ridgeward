"""Danger-rating trend report over published bulletin history.

Split from ``forecast_trends``: the problem-mix trend stays
there with the shared window, region, and payload mechanics,
while the elevation-band danger movement -- averages, halves,
and the earliest-to-latest headline -- reads on its own.
"""

from __future__ import annotations

import sqlite3

from ridgeward import timeutil, vocab
from ridgeward.forecast_trends import (
    PUBLISHED_STATUSES,
    trend_region_pk,
    trend_window,
    window_payload,
)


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
    start, midpoint, end = trend_window(at, days)
    region_pk = trend_region_pk(conn, region_code)
    rows = conn.execute(
        "SELECT r.band, r.level, r.trend, b.code AS bulletin_code, b.valid_from "
        "FROM forecast_ratings r JOIN forecast_bulletins b ON b.id = r.bulletin_id "
        f"WHERE b.status IN {PUBLISHED_STATUSES} AND b.valid_from >= ? AND b.valid_from < ? "
        "AND (? IS NULL OR b.region_id = ?) ORDER BY b.valid_from, b.code, r.band",
        (timeutil.format_datetime(start), timeutil.format_datetime(end), region_pk, region_pk),
    ).fetchall()
    by_band: dict[str, list[sqlite3.Row]] = {}
    overall: dict[str, int] = {}
    for row in rows:
        by_band.setdefault(str(row["band"]), []).append(row)
        code = str(row["bulletin_code"])
        overall[code] = max(overall.get(code, 0), int(row["level"]))
    bands: dict[str, dict[str, object]] = {}
    for band in vocab.ELEVATION_BANDS:
        band_rows = by_band.get(band, [])
        levels = [int(row["level"]) for row in band_rows]
        first = [
            int(row["level"])
            for row in band_rows
            if timeutil.parse_stored_datetime(str(row["valid_from"])) < midpoint
        ]
        second = [
            int(row["level"])
            for row in band_rows
            if timeutil.parse_stored_datetime(str(row["valid_from"])) >= midpoint
        ]
        bands[band] = {
            "ratings": len(levels),
            "avg_level_x100": round(100 * sum(levels) / len(levels)) if levels else None,
            "max_level": max(levels) if levels else None,
            "considerable_or_worse": sum(1 for level in levels if level >= 3),
            "rising": sum(1 for row in band_rows if row["trend"] == "rising"),
            "falling": sum(1 for row in band_rows if row["trend"] == "falling"),
            "first_half_avg_x100": round(100 * sum(first) / len(first)) if first else None,
            "second_half_avg_x100": round(100 * sum(second) / len(second)) if second else None,
        }
    ordered = list(overall.values())
    return {
        **window_payload(start, midpoint, end, days, region_code),
        "bulletins": len(ordered),
        "bands": bands,
        "earliest_overall_danger": ordered[0] if ordered else None,
        "latest_overall_danger": ordered[-1] if ordered else None,
        "overall_delta": (ordered[-1] - ordered[0]) if ordered else None,
        "peak_overall_danger": max(ordered) if ordered else None,
    }
