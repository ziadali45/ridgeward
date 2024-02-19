"""Field exposure totals by member and by zone.

Totals clip each exposure window to the reporting window and
accumulate exact minutes. Recording and listing exposure stay
in exposure."""

from __future__ import annotations

from datetime import date, timedelta

from ridgeward import (
    members,
    records,
    timeutil,
    wellness,
    wellness_sleep,
)
from ridgeward.exposure import _EXPOSURE_SELECT


def _clipped_minutes(started: str, ended: str, start: date, end: date) -> int:
    """Exposure minutes inside an inclusive date window, clipped exactly."""
    begin = max(timeutil.parse_stored_datetime(started), wellness_sleep.day_start(start))
    day_after = wellness_sleep.day_start(end + timedelta(days=1))
    finish = min(timeutil.parse_stored_datetime(ended), day_after)
    return max(0, int((finish - begin).total_seconds()) // 60)


def _accumulate(
    totals: dict[str, dict[str, object]],
    key_field: str,
    row: records.Row,
    minutes: int,
    start: date,
    end: date,
) -> dict[str, object]:
    """Add one clipped log row to a per-member or per-zone totals entry."""
    key = str(row[key_field])
    kind = str(row["kind"])
    altitude_m = row["altitude_m"]
    temperature_c_x10 = row["temperature_c_x10"]
    entry = totals.setdefault(
        key,
        {
            key_field: key,
            "from_on": start.isoformat(),
            "to_on": end.isoformat(),
            "total_minutes": 0,
            "by_kind": {},
            "logs": 0,
            "max_altitude_m": None,
            "min_temperature_c_x10": None,
        },
    )
    entry["total_minutes"] = int(str(entry["total_minutes"])) + minutes
    entry["logs"] = int(str(entry["logs"])) + 1
    by_kind = records.int_dict(entry["by_kind"], "exposure by_kind")
    by_kind[kind] = by_kind.get(kind, 0) + minutes
    entry["by_kind"] = by_kind
    if altitude_m is not None:
        current = entry["max_altitude_m"]
        entry["max_altitude_m"] = (
            int(str(altitude_m))
            if current is None
            else max(int(str(current)), int(str(altitude_m)))
        )
    if temperature_c_x10 is not None:
        current_temp = entry["min_temperature_c_x10"]
        entry["min_temperature_c_x10"] = (
            int(str(temperature_c_x10))
            if current_temp is None
            else min(int(str(current_temp)), int(str(temperature_c_x10)))
        )
    return entry


def _finalize(totals: dict[str, dict[str, object]]) -> list[dict[str, object]]:
    """Sorted totals with the exact average log length in hundredths."""
    ordered = [totals[code] for code in sorted(totals)]
    for entry in ordered:
        logs = int(str(entry["logs"]))
        entry["avg_minutes_x100"] = int(str(entry["total_minutes"])) * 100 // logs if logs else 0
    return ordered


def exposure_totals(
    conn: records.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
    member_code: str | None = None,
) -> list[dict[str, object]]:
    """Per-member exposure minutes by kind over a window (clipped)."""
    start, end = wellness.window_dates(from_on, to_on)
    member_pk = members.member_id(conn, member_code) if member_code else None
    rows = conn.execute(
        _EXPOSURE_SELECT + "WHERE (? IS NULL OR e.member_id = ?) "
        "AND e.started_at < ? AND e.ended_at > ? ORDER BY m.code, e.started_at",
        (
            member_pk,
            member_pk,
            timeutil.format_datetime(wellness_sleep.day_start(end + timedelta(days=1))),
            timeutil.format_datetime(wellness_sleep.day_start(start)),
        ),
    ).fetchall()
    totals: dict[str, dict[str, object]] = {}
    for row in rows:
        minutes = _clipped_minutes(str(row["started_at"]), str(row["ended_at"]), start, end)
        if not minutes:
            continue
        _accumulate(totals, "member_code", row, minutes, start, end)
    return _finalize(totals)


def exposure_by_zone(
    conn: records.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    """Per-zone exposure minutes and distinct members over a window."""
    start, end = wellness.window_dates(from_on, to_on)
    rows = conn.execute(
        _EXPOSURE_SELECT + "WHERE e.zone_id IS NOT NULL AND e.started_at < ? "
        "AND e.ended_at > ? ORDER BY z.code, e.started_at",
        (
            timeutil.format_datetime(wellness_sleep.day_start(end + timedelta(days=1))),
            timeutil.format_datetime(wellness_sleep.day_start(start)),
        ),
    ).fetchall()
    totals: dict[str, dict[str, object]] = {}
    seen: dict[str, set[str]] = {}
    for row in rows:
        minutes = _clipped_minutes(str(row["started_at"]), str(row["ended_at"]), start, end)
        if not minutes:
            continue
        zone_code = str(row["zone_code"])
        entry = _accumulate(totals, "zone_code", row, minutes, start, end)
        seen.setdefault(zone_code, set()).add(str(row["member_code"]))
        entry["members"] = len(seen[zone_code])
    return _finalize(totals)
