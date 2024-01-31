"""Shared forecast-report helpers: moment, live row, coverage.

Every forecast report answers for an explicit moment and a region's
live bulletin; resolving that moment, finding the live and last
published rows, measuring coverage over the next 72 hours, and
naming the next scheduled bulletin are the mechanics the current,
public, stale, and problem reports all share.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from ridgeward import forecast_regions, timeutil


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


def _coverage(
    conn: sqlite3.Connection, region_id: object, moment: str, horizon_hours: int = 72
) -> dict[str, object]:
    """How much of the next horizon published bulletins actually cover.

    Intervals are merged before measuring, so two adjacent bulletins
    read as continuous cover and an overlap never double-counts. The
    contiguous covered-until is what a duty officer quotes: the moment
    the public stops having a live statement.
    """
    start = timeutil.parse_stored_datetime(moment)
    horizon_end = start + timedelta(hours=horizon_hours)
    rows = conn.execute(
        "SELECT valid_from, valid_until FROM forecast_bulletins "
        "WHERE region_id = ? AND status = 'published' "
        "AND valid_until > ? AND valid_from < ? ORDER BY valid_from",
        (region_id, moment, timeutil.format_datetime(horizon_end)),
    ).fetchall()
    intervals: list[tuple[datetime, datetime]] = []
    for row in rows:
        begins = max(timeutil.parse_stored_datetime(str(row["valid_from"])), start)
        finishes = min(timeutil.parse_stored_datetime(str(row["valid_until"])), horizon_end)
        if intervals and begins <= intervals[-1][1]:
            intervals[-1] = (intervals[-1][0], max(intervals[-1][1], finishes))
        else:
            intervals.append((begins, finishes))
    covered_seconds = sum((end - begin).total_seconds() for begin, end in intervals)
    uncovered_hours = horizon_hours - covered_seconds / 3600
    covered_until = None
    if intervals and intervals[0][0] <= start:
        covered_until = timeutil.format_datetime(intervals[0][1])
    next_from = None
    for row in rows:
        if str(row["valid_from"]) > moment:
            next_from = str(row["valid_from"])
            break
    return {
        "covered_until": covered_until,
        "uncovered_hours_next_72": round(uncovered_hours, 2),
        "next_published_from": next_from,
    }


def _next_scheduled(
    conn: sqlite3.Connection, region_id: object, moment: str
) -> dict[str, object] | None:
    row = conn.execute(
        "SELECT code, status, valid_from FROM forecast_bulletins "
        "WHERE region_id = ? AND status IN ('draft', 'in_review') AND valid_until > ? "
        "ORDER BY valid_from LIMIT 1",
        (region_id, moment),
    ).fetchone()
    if row is None:
        return None
    return {"code": row["code"], "status": row["status"], "valid_from": row["valid_from"]}
