"""Field exposure logs: time actually spent on the mountain.

Each log is one member, one kind of field work, and an exact
start/end window of at most sixteen hours, with optional zone,
altitude, and temperature in integer tenths of a degree Celsius. A
member cannot be in two places at once, so overlapping logs for one
member are refused; totals clip logs to the report window exactly
instead of rounding whole logs in or out.
"""

from __future__ import annotations

from ridgeward import (
    members,
    records,
    timeutil,
    validation,
    vocab_wellness,
    wellness,
    zones,
)
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_EXPOSURE_SELECT = (
    "SELECT e.*, m.code AS member_code, z.code AS zone_code "
    "FROM exposure_logs e JOIN members m ON m.id = e.member_id "
    "LEFT JOIN zones z ON z.id = e.zone_id "
)
_EXPOSURE_FIELDS: tuple[str, ...] = records.field_tuple(
    "id member_code zone_code kind started_at ended_at altitude_m temperature_c_x10 notes"
)


def _exposure_dict(row: records.Row) -> dict[str, object]:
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
    conn: records.Connection,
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
