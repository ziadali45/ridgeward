"""Measured duty: shift and exposure periods, merged exactly.

Duty is measured, not claimed: rostered shift assignments
(assigned, confirmed, or completed on a non-cancelled shift)
plus field exposure logs, fetched for a whole roster in two
queries and merged so overlapping shift and exposure time
counts once. ``fatigue`` judges the measured periods against
each member's rest rule; this module only measures.
"""

from __future__ import annotations

import itertools
from datetime import date, datetime, timedelta

from ridgeward import records, timeutil, wellness_sleep

Period = tuple[datetime, datetime]


def _raw_duty(
    conn: records.Connection, member_pks: list[int], *, since: datetime, until: datetime
) -> dict[int, tuple[list[Period], list[Period]]]:
    """Shift and exposure periods per member, two queries for any roster.

    Periods come back unclipped; merging and window clipping happen
    in Python so one fetch serves every trailing window.
    """
    raw: dict[int, tuple[list[Period], list[Period]]] = {pk: ([], []) for pk in member_pks}
    if not member_pks:
        return raw
    placeholders = ", ".join("?" for _ in member_pks)
    window = (timeutil.format_datetime(until), timeutil.format_datetime(since))
    shift_rows = conn.execute(
        "SELECT a.member_id, s.starts_at, s.ends_at FROM assignments a "
        "JOIN shifts s ON s.id = a.shift_id "
        f"WHERE a.member_id IN ({placeholders}) "
        "AND a.status IN ('assigned', 'confirmed', 'completed') "
        "AND s.status != 'cancelled' AND s.starts_at < ? AND s.ends_at > ?",
        (*member_pks, *window),
    ).fetchall()
    for row in shift_rows:
        raw[int(row["member_id"])][0].append(
            (
                timeutil.parse_stored_datetime(str(row["starts_at"])),
                timeutil.parse_stored_datetime(str(row["ends_at"])),
            )
        )
    exposure_rows = conn.execute(
        "SELECT member_id, started_at, ended_at FROM exposure_logs "
        f"WHERE member_id IN ({placeholders}) "
        "AND started_at < ? AND ended_at > ?",
        (*member_pks, *window),
    ).fetchall()
    for row in exposure_rows:
        raw[int(row["member_id"])][1].append(
            (
                timeutil.parse_stored_datetime(str(row["started_at"])),
                timeutil.parse_stored_datetime(str(row["ended_at"])),
            )
        )
    return raw


def _merge(raw: list[Period], since: datetime, until: datetime) -> list[Period]:
    """Clip periods to a window and merge overlaps so time counts once."""
    merged: list[Period] = []
    for start, end in sorted(raw):
        start, end = max(start, since), min(end, until)
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def duty_periods_by_member(
    conn: records.Connection, member_pks: list[int], *, since: datetime, until: datetime
) -> dict[int, list[Period]]:
    """Merged duty periods for a whole roster in two queries."""
    raw = _raw_duty(conn, member_pks, since=since, until=until)
    return {pk: _merge(shifts + exposure, since, until) for pk, (shifts, exposure) in raw.items()}


def _minutes(periods: list[Period]) -> int:
    return sum(int((end - start).total_seconds()) // 60 for start, end in periods)


def _duty_days(periods: list[Period]) -> list[date]:
    days: set[date] = set()
    for start, end in periods:
        day = start.date()
        last = (end - timedelta(minutes=1)).date() if end > start else day
        while day <= last:
            days.add(day)
            day += timedelta(days=1)
    return sorted(days)


def _longest_run(days: list[date]) -> int:
    longest = run = 0
    previous: date | None = None
    for day in days:
        run = run + 1 if previous is not None and day - previous == timedelta(days=1) else 1
        longest = max(longest, run)
        previous = day
    return longest


def _current_streak(days: list[date], on: date) -> int:
    present = set(days)
    streak = 0
    day = on
    while day in present:
        streak += 1
        day -= timedelta(days=1)
    return streak


def _shortest_gap(periods: list[Period]) -> int | None:
    gaps = [
        int((later[0] - earlier[1]).total_seconds()) // 60
        for earlier, later in itertools.pairwise(periods)
    ]
    return min(gaps) if gaps else None


# One member's measured duty: merged 28-day periods plus the
# shift/exposure split of trailing-7d minutes, fetched in batch.
_Duty = tuple[list[Period], int, int]


def _duty_by_member(conn: records.Connection, member_pks: list[int], on: date) -> dict[int, _Duty]:
    """Measured duty for a roster: two queries however large it is."""
    until = wellness_sleep.day_start(on + timedelta(days=1))
    since_28 = until - timedelta(days=28)
    since_7 = until - timedelta(days=7)
    raw = _raw_duty(conn, member_pks, since=since_28, until=until)

    def clipped_minutes(periods: list[Period]) -> int:
        return sum(
            _minutes([(max(start, since_7), min(end, until))])
            for start, end in periods
            if end > since_7 and start < until
        )

    return {
        pk: (
            _merge(shifts + exposure, since_28, until),
            clipped_minutes(shifts),
            clipped_minutes(exposure),
        )
        for pk, (shifts, exposure) in raw.items()
    }
