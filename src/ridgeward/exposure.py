"""Field exposure logs: time actually spent on the mountain.

Each log is one member, one kind of field work, and an exact
start/end window of at most sixteen hours, with optional zone,
altitude, and temperature in integer tenths of a degree Celsius. A
member cannot be in two places at once, so overlapping logs for one
member are refused; totals clip logs to the report window exactly
instead of rounding whole logs in or out.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from ridgeward import members, records, timeutil, validation, vocab_wellness, wellness, zones
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_EXPOSURE_SELECT = (
    "SELECT e.*, m.code AS member_code, z.code AS zone_code "
    "FROM exposure_logs e JOIN members m ON m.id = e.member_id "
    "LEFT JOIN zones z ON z.id = e.zone_id "
)
_EXPOSURE_FIELDS = (
    "id",
    "member_code",
    "zone_code",
    "kind",
    "started_at",
    "ended_at",
    "altitude_m",
    "temperature_c_x10",
    "notes",
)


def _exposure_dict(row: sqlite3.Row) -> dict[str, object]:
    record = records.row_dict(row, _EXPOSURE_FIELDS)
    started = timeutil.parse_stored_datetime(str(record["started_at"]))
    ended = timeutil.parse_stored_datetime(str(record["ended_at"]))
    record["minutes"] = int((ended - started).total_seconds()) // 60
    return record


def add_exposure(
    store: Store,
    actor: str,
    *,
    member_code: str,
    kind: str,
    started_at: str,
    ended_at: str,
    zone_code: str | None = None,
    altitude_m: int | None = None,
    temperature_c_x10: int | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_kind = validation.require_choice(kind, "kind", vocab_wellness.EXPOSURE_KINDS)
    started = timeutil.parse_datetime(started_at, "started_at")
    ended = timeutil.parse_datetime(ended_at, "ended_at")
    if ended <= started:
        raise ValidationError("ended_at must be after started_at", code="exposure_window_invalid")
    minutes = int((ended - started).total_seconds()) // 60
    if minutes > vocab_wellness.MAX_EXPOSURE_MINUTES:
        raise ValidationError(
            f"an exposure log may not exceed {vocab_wellness.MAX_EXPOSURE_MINUTES} minutes",
            code="exposure_too_long",
        )
    clean_altitude = validation.optional_int(
        altitude_m, "altitude_m", minimum=0, maximum=vocab_wellness.MAX_ALTITUDE_M
    )
    clean_temperature = validation.optional_int(
        temperature_c_x10,
        "temperature_c_x10",
        minimum=vocab_wellness.MIN_TEMPERATURE_C_X10,
        maximum=vocab_wellness.MAX_TEMPERATURE_C_X10,
    )
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        member = members.get_member(store.conn, member_code)
        zone_pk = zones.zone_id(store.conn, zone_code) if zone_code else None
        clash = store.conn.execute(
            "SELECT id, kind, started_at, ended_at FROM exposure_logs "
            "WHERE member_id = ? AND started_at < ? AND ended_at > ? ORDER BY started_at LIMIT 1",
            (
                member["id"],
                timeutil.format_datetime(ended),
                timeutil.format_datetime(started),
            ),
        ).fetchone()
        if clash is not None:
            raise ConflictError(
                f"member {member['code']} already has a {clash['kind']} exposure "
                f"({clash['started_at']} to {clash['ended_at']}) overlapping this log",
                code="exposure_overlap",
            )
        new_id = store.insert_audited(
            actor,
            "create",
            "exposure_log",
            "INSERT INTO exposure_logs(member_id, zone_id, kind, started_at, ended_at, "
            "altitude_m, temperature_c_x10, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                member["id"],
                zone_pk,
                clean_kind,
                timeutil.format_datetime(started),
                timeutil.format_datetime(ended),
                clean_altitude,
                clean_temperature,
                clean_notes,
                stamp,
                stamp,
            ),
            {"member": member["code"], "kind": clean_kind, "minutes": minutes},
        )
    row = store.conn.execute(_EXPOSURE_SELECT + "WHERE e.id = ?", (new_id,)).fetchone()
    return _exposure_dict(row)


def list_exposure(
    conn: sqlite3.Connection,
    *,
    member_code: str | None = None,
    zone_code: str | None = None,
    kind: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    min_minutes: int | None = None,
) -> list[dict[str, object]]:
    member_pk = members.member_id(conn, member_code) if member_code else None
    clean_min = validation.optional_int(min_minutes, "min_minutes", minimum=1, maximum=960)
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    clean_kind = validation.optional_choice(kind, "kind", vocab_wellness.EXPOSURE_KINDS)
    start, end = wellness.window_dates(from_on, to_on) if (from_on or to_on) else (None, None)
    rows = conn.execute(
        _EXPOSURE_SELECT + "WHERE (? IS NULL OR e.member_id = ?) "
        "AND (? IS NULL OR e.zone_id = ?) AND (? IS NULL OR e.kind = ?) "
        "AND (? IS NULL OR date(e.started_at) >= ?) "
        "AND (? IS NULL OR date(e.started_at) <= ?) "
        "ORDER BY e.started_at, m.code, e.id",
        (
            member_pk,
            member_pk,
            zone_pk,
            zone_pk,
            clean_kind,
            clean_kind,
            start.isoformat() if start else None,
            start.isoformat() if start else None,
            end.isoformat() if end else None,
            end.isoformat() if end else None,
        ),
    ).fetchall()
    records_out = [_exposure_dict(row) for row in rows]
    if clean_min is not None:
        records_out = [r for r in records_out if int(str(r["minutes"])) >= clean_min]
    return records_out


def _clipped_minutes(started: str, ended: str, start: date, end: date) -> int:
    """Exposure minutes inside an inclusive date window, clipped exactly."""
    begin = max(timeutil.parse_stored_datetime(started), wellness.day_start(start))
    finish = min(timeutil.parse_stored_datetime(ended), wellness.day_start(end + timedelta(days=1)))
    return max(0, int((finish - begin).total_seconds()) // 60)


def _accumulate(
    totals: dict[str, dict[str, object]],
    key_field: str,
    key: str,
    kind: str,
    minutes: int,
    start: date,
    end: date,
    altitude_m: object = None,
    temperature_c_x10: object = None,
) -> dict[str, object]:
    """Add one clipped log to a per-member or per-zone totals entry."""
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
    by_kind = entry["by_kind"]
    assert isinstance(by_kind, dict)
    by_kind[kind] = int(by_kind.get(kind, 0)) + minutes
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
    conn: sqlite3.Connection,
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
            timeutil.format_datetime(wellness.day_start(end + timedelta(days=1))),
            timeutil.format_datetime(wellness.day_start(start)),
        ),
    ).fetchall()
    totals: dict[str, dict[str, object]] = {}
    for row in rows:
        minutes = _clipped_minutes(str(row["started_at"]), str(row["ended_at"]), start, end)
        if not minutes:
            continue
        _accumulate(
            totals,
            "member_code",
            str(row["member_code"]),
            str(row["kind"]),
            minutes,
            start,
            end,
            altitude_m=row["altitude_m"],
            temperature_c_x10=row["temperature_c_x10"],
        )
    return _finalize(totals)


def exposure_by_zone(
    conn: sqlite3.Connection,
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
            timeutil.format_datetime(wellness.day_start(end + timedelta(days=1))),
            timeutil.format_datetime(wellness.day_start(start)),
        ),
    ).fetchall()
    totals: dict[str, dict[str, object]] = {}
    seen: dict[str, set[str]] = {}
    for row in rows:
        minutes = _clipped_minutes(str(row["started_at"]), str(row["ended_at"]), start, end)
        if not minutes:
            continue
        zone_code = str(row["zone_code"])
        entry = _accumulate(
            totals,
            "zone_code",
            zone_code,
            str(row["kind"]),
            minutes,
            start,
            end,
            altitude_m=row["altitude_m"],
            temperature_c_x10=row["temperature_c_x10"],
        )
        seen.setdefault(zone_code, set()).add(str(row["member_code"]))
        entry["members"] = len(seen[zone_code])
    return _finalize(totals)
