"""Weather and avalanche observations, and trail closures.

A closure drives the zone status: opening an active closure closes the
zone, and lifting the last active closure reopens it. Overlapping active
closures on one zone are refused so the reason on record stays unambiguous.
"""

from __future__ import annotations

import sqlite3

from ridgeward import audit, vocab, zones
from ridgeward.errors import ConflictError, NotFoundError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_datetime, now_utc, parse_datetime
from ridgeward.validation import (
    optional_int,
    optional_text,
    require_choice,
    require_int,
    require_text,
)


def add_observation(
    store: Store,
    actor: str,
    *,
    kind: str,
    summary: str,
    observer: str,
    observed_at: str | None = None,
    zone_code: str | None = None,
    temperature_c: int | None = None,
    wind_kph: int | None = None,
    new_snow_cm: int | None = None,
    danger_level: int | None = None,
) -> dict[str, object]:
    clean_kind = require_choice(kind, "kind", vocab.OBSERVATION_KINDS)
    clean_summary = require_text(summary, "summary", max_length=500)
    clean_observer = require_text(observer, "observer", max_length=120)
    observed = parse_datetime(observed_at, "observed_at") if observed_at else now_utc()
    if observed > now_utc():
        raise ValidationError("observed_at must not be in the future", code="date_in_future")
    clean_temp = optional_int(temperature_c, "temperature_c", minimum=-60, maximum=45)
    clean_wind = optional_int(wind_kph, "wind_kph", minimum=0, maximum=300)
    clean_snow = optional_int(new_snow_cm, "new_snow_cm", minimum=0, maximum=300)
    clean_danger = optional_int(danger_level, "danger_level", minimum=1, maximum=5)
    if clean_kind == "avalanche" and clean_danger is None:
        raise ValidationError(
            "avalanche observations require a danger_level from 1 to 5",
            code="danger_level_required",
        )
    if clean_kind == "weather" and clean_temp is None and clean_wind is None and clean_snow is None:
        raise ValidationError(
            "weather observations require at least one of temperature_c, wind_kph, new_snow_cm",
            code="weather_reading_required",
        )
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code) if zone_code else None
        cursor = store.conn.execute(
            "INSERT INTO observations(zone_id, observed_at, kind, temperature_c, "
            "wind_kph, new_snow_cm, danger_level, summary, observer, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                zone_pk,
                format_datetime(observed),
                clean_kind,
                clean_temp,
                clean_wind,
                clean_snow,
                clean_danger,
                clean_summary,
                clean_observer,
                format_datetime(now_utc()),
            ),
        )
        new_id = int(cursor.lastrowid or 0)
        audit.record(store.conn, actor, "create", "observation", new_id, {"kind": clean_kind})
    row = store.conn.execute(
        "SELECT o.*, z.code AS zone_code FROM observations o "
        "LEFT JOIN zones z ON z.id = o.zone_id WHERE o.id = ?",
        (new_id,),
    ).fetchone()
    return _observation_dict(row)


def _observation_dict(row: sqlite3.Row) -> dict[str, object]:
    return {
        "id": row["id"],
        "zone_code": row["zone_code"],
        "observed_at": row["observed_at"],
        "kind": row["kind"],
        "temperature_c": row["temperature_c"],
        "wind_kph": row["wind_kph"],
        "new_snow_cm": row["new_snow_cm"],
        "danger_level": row["danger_level"],
        "summary": row["summary"],
        "observer": row["observer"],
    }


def list_observations(
    conn: sqlite3.Connection,
    *,
    kind: str | None = None,
    zone_code: str | None = None,
    limit: int = 200,
) -> list[dict[str, object]]:
    clean_kind = require_choice(kind, "kind", vocab.OBSERVATION_KINDS) if kind else None
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    clean_limit = require_int(limit, "limit", minimum=1, maximum=5000)
    rows = conn.execute(
        "SELECT o.*, z.code AS zone_code FROM observations o "
        "LEFT JOIN zones z ON z.id = o.zone_id "
        "WHERE (? IS NULL OR o.kind = ?) AND (? IS NULL OR o.zone_id = ?) "
        "ORDER BY o.observed_at DESC, o.id DESC LIMIT ?",
        (clean_kind, clean_kind, zone_pk, zone_pk, clean_limit),
    ).fetchall()
    return [_observation_dict(row) for row in rows]


def _closure_dict(row: sqlite3.Row) -> dict[str, object]:
    return {
        "id": row["id"],
        "zone_code": row["zone_code"],
        "starts_at": row["starts_at"],
        "ends_at": row["ends_at"],
        "reason": row["reason"],
        "status": row["status"],
        "note": row["note"],
    }


_CLOSURE_SELECT = (
    "SELECT c.*, z.code AS zone_code FROM closures c JOIN zones z ON z.id = c.zone_id "
)


def create_closure(
    store: Store,
    actor: str,
    *,
    zone_code: str,
    reason: str,
    starts_at: str | None = None,
    ends_at: str | None = None,
    note: str = "",
) -> dict[str, object]:
    clean_reason = require_choice(reason, "reason", vocab.CLOSURE_REASONS)
    starts = parse_datetime(starts_at, "starts_at") if starts_at else now_utc()
    ends = parse_datetime(ends_at, "ends_at") if ends_at else None
    if ends is not None and ends <= starts:
        raise ValidationError("ends_at must be after starts_at", code="closure_window_invalid")
    clean_note = optional_text(note, "note", max_length=1000)
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        zone = zones.get_zone(store.conn, zone_code)
        overlap = store.conn.execute(
            "SELECT id FROM closures WHERE zone_id = ? AND status = 'active' "
            "AND starts_at < COALESCE(?, '9999-12-31T23:59:59') "
            "AND COALESCE(ends_at, '9999-12-31T23:59:59') > ?",
            (
                zone["id"],
                format_datetime(ends) if ends else None,
                format_datetime(starts),
            ),
        ).fetchone()
        if overlap is not None:
            raise ConflictError(
                f"zone {zone['code']} already has an active closure in that window",
                code="closure_overlap",
            )
        cursor = store.conn.execute(
            "INSERT INTO closures(zone_id, starts_at, ends_at, reason, status, note, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, 'active', ?, ?, ?)",
            (
                zone["id"],
                format_datetime(starts),
                format_datetime(ends) if ends else None,
                clean_reason,
                clean_note,
                stamp,
                stamp,
            ),
        )
        new_id = int(cursor.lastrowid or 0)
        store.conn.execute(
            "UPDATE zones SET status = 'closed', updated_at = ? WHERE id = ?",
            (stamp, zone["id"]),
        )
        audit.record(
            store.conn,
            actor,
            "create",
            "closure",
            new_id,
            {"zone": zone["code"], "reason": clean_reason},
        )
    row = store.conn.execute(_CLOSURE_SELECT + "WHERE c.id = ?", (new_id,)).fetchone()
    return _closure_dict(row)


def lift_closure(store: Store, actor: str, closure_id: int) -> dict[str, object]:
    clean_id = require_int(closure_id, "closure_id", minimum=1)
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        row = store.conn.execute(_CLOSURE_SELECT + "WHERE c.id = ?", (clean_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"no closure with id {clean_id}", code="closure_not_found")
        if row["status"] == "lifted":
            raise ValidationError(f"closure {clean_id} is already lifted", code="no_changes")
        store.conn.execute(
            "UPDATE closures SET status = 'lifted', updated_at = ? WHERE id = ?",
            (stamp, clean_id),
        )
        remaining = store.conn.execute(
            "SELECT COUNT(*) AS n FROM closures WHERE zone_id = ? AND status = 'active'",
            (row["zone_id"],),
        ).fetchone()
        if int(remaining["n"]) == 0:
            store.conn.execute(
                "UPDATE zones SET status = 'open', updated_at = ? "
                "WHERE id = ? AND status = 'closed'",
                (stamp, row["zone_id"]),
            )
        audit.record(store.conn, actor, "lift", "closure", clean_id, {"zone": row["zone_code"]})
    lifted = store.conn.execute(_CLOSURE_SELECT + "WHERE c.id = ?", (clean_id,)).fetchone()
    return _closure_dict(lifted)


def list_closures(
    conn: sqlite3.Connection,
    *,
    zone_code: str | None = None,
    status: str | None = None,
    limit: int = 200,
) -> list[dict[str, object]]:
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    clean_status = require_choice(status, "status", vocab.CLOSURE_STATUSES) if status else None
    rows = conn.execute(
        _CLOSURE_SELECT + "WHERE (? IS NULL OR c.zone_id = ?) AND (? IS NULL OR c.status = ?) "
        "ORDER BY c.starts_at DESC, c.id DESC LIMIT ?",
        (zone_pk, zone_pk, clean_status, clean_status, limit),
    ).fetchall()
    return [_closure_dict(row) for row in rows]
