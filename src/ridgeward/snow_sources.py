"""Water sources: reservoirs, their levels, and audited adjustments.

Every level change is an adjustment row with a reason: a manual draw
or refill through ``source-adjust``, or the draw a completed
production run makes. The level can never go negative or over
capacity, and a run that needs more water than the source holds is
refused before anything is written.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, snowmaking_common, timeutil, validation, vocab_snowmaking
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_SOURCE_SELECT = (
    "SELECT s.*, "
    "(SELECT COUNT(*) FROM snow_source_adjustments a WHERE a.source_id = s.id) "
    "AS adjustments_total, "
    "(SELECT COALESCE(SUM(a.litres), 0) FROM snow_source_adjustments a "
    "WHERE a.source_id = s.id AND a.kind = 'draw') AS total_drawn_litres, "
    "(SELECT COALESCE(SUM(a.litres), 0) FROM snow_source_adjustments a "
    "WHERE a.source_id = s.id AND a.kind = 'refill') AS total_refilled_litres "
    "FROM snow_sources s "
)
_SOURCE_FIELDS_TEXT = (
    "id code name capacity_litres level_litres refill_lpm low_level_pct "
    "adjustments_total total_drawn_litres total_refilled_litres notes"
)
_SOURCE_FIELDS: tuple[str, ...] = tuple(_SOURCE_FIELDS_TEXT.split())
_ADJUSTMENT_SELECT = (
    "SELECT a.*, s.code AS source_code, r.code AS run_code "
    "FROM snow_source_adjustments a JOIN snow_sources s ON s.id = a.source_id "
    "LEFT JOIN snow_runs r ON r.id = a.run_id "
)
_ADJUSTMENT_FIELDS_TEXT = "id source_code run_code kind litres reason at level_after_litres"
_ADJUSTMENT_FIELDS: tuple[str, ...] = tuple(_ADJUSTMENT_FIELDS_TEXT.split())


def _source_dict(row: sqlite3.Row) -> dict[str, object]:
    source = records.row_dict(row, _SOURCE_FIELDS)
    level = int(str(source["level_litres"]))
    capacity = int(str(source["capacity_litres"]))
    refill = int(str(source["refill_lpm"]))
    source["level_pct_x10"] = snowmaking_common.pct_x10(level, capacity)
    source["headroom_litres"] = capacity - level
    source["low"] = level * 100 <= capacity * int(str(source["low_level_pct"]))
    source["hours_to_full_x10"] = (
        snowmaking_common.ratio_round((capacity - level) * 10, refill * 60) if refill > 0 else None
    )
    return source


def get_source(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _SOURCE_SELECT + "WHERE s.code = ?", code, "water source", "source_not_found"
    )
    return _source_dict(row)


def create_source(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    capacity_litres: int,
    level_litres: int,
    refill_lpm: int = 0,
    low_level_pct: int = vocab_snowmaking.DEFAULT_LOW_LEVEL_PCT,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "source code")
    clean_name = validation.require_text(name, "name", max_length=160)
    capacity = validation.require_int(
        capacity_litres, "capacity_litres", minimum=1, maximum=vocab_snowmaking.MAX_CAPACITY_LITRES
    )
    level = validation.require_int(
        level_litres, "level_litres", minimum=0, maximum=vocab_snowmaking.MAX_CAPACITY_LITRES
    )
    if level > capacity:
        raise ValidationError(
            f"level_litres {level} exceeds capacity_litres {capacity}",
            code="level_over_capacity",
        )
    refill = validation.require_int(
        refill_lpm, "refill_lpm", minimum=0, maximum=vocab_snowmaking.MAX_REFILL_LPM
    )
    low_pct = validation.require_int(low_level_pct, "low_level_pct", minimum=0, maximum=100)
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        records.ensure_code_available(
            store.conn, "snow_sources", clean_code, "water source", "duplicate_source_code"
        )
        store.insert_audited(
            actor,
            "create",
            "snow_source",
            "INSERT INTO snow_sources(code, name, capacity_litres, level_litres, "
            "refill_lpm, low_level_pct, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_name,
                capacity,
                level,
                refill,
                low_pct,
                validation.optional_text(notes, "notes"),
                stamp,
                stamp,
            ),
            {"code": clean_code, "capacity_litres": capacity},
        )
    return get_source(store.conn, clean_code)


def list_sources(
    conn: sqlite3.Connection, *, low_only: bool = False, search: str | None = None
) -> list[dict[str, object]]:
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _SOURCE_SELECT
        + "WHERE (? IS NULL OR s.code LIKE ? ESCAPE '\\' OR s.name LIKE ? ESCAPE '\\') "
        "ORDER BY s.code",
        (pattern,) * 3,
    ).fetchall()
    found = [_source_dict(row) for row in rows]
    return [source for source in found if source["low"]] if low_only else found


def list_adjustments(conn: sqlite3.Connection, source_code: str) -> list[dict[str, object]]:
    source = get_source(conn, source_code)
    return records.list_rows(
        conn,
        _ADJUSTMENT_SELECT + "WHERE a.source_id = ? ORDER BY a.at, a.id",
        (source["id"],),
        _ADJUSTMENT_FIELDS,
    )


def apply_adjustment(
    store: Store,
    actor: str,
    source: dict[str, object],
    *,
    kind: str,
    litres: int,
    reason: str,
    at_stamp: str,
    run_id: int | None = None,
) -> dict[str, object]:
    """Move a source level inside the caller's write transaction.

    Refuses a draw past empty and a refill past capacity; the
    adjustment row and its audit land with the level update.
    """
    level = int(str(source["level_litres"]))
    capacity = int(str(source["capacity_litres"]))
    new_level = level - litres if kind == "draw" else level + litres
    if new_level < 0:
        raise ConflictError(
            f"water source {source['code']} holds {level} litres, cannot draw {litres}",
            code="insufficient_water",
        )
    if new_level > capacity:
        raise ConflictError(
            f"water source {source['code']} has {capacity - level} litres of "
            f"headroom, cannot refill {litres}",
            code="source_over_capacity",
        )
    stamp = timeutil.now_stamp()
    adjustment_id = store.insert_audited(
        actor,
        kind,
        "snow_source_adjustment",
        "INSERT INTO snow_source_adjustments(source_id, run_id, kind, litres, "
        "reason, at, level_after_litres, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (source["id"], run_id, kind, litres, reason, at_stamp, new_level, stamp, stamp),
        {"source": source["code"], "litres": litres, "level_after_litres": new_level},
    )
    store.conn.execute(
        "UPDATE snow_sources SET level_litres = ?, updated_at = ? WHERE id = ?",
        (new_level, stamp, source["id"]),
    )
    row = store.conn.execute(_ADJUSTMENT_SELECT + "WHERE a.id = ?", (adjustment_id,)).fetchone()
    adjustment = records.row_dict(row, _ADJUSTMENT_FIELDS)
    adjustment["source_level_litres"] = new_level
    adjustment["source_low"] = new_level * 100 <= capacity * int(str(source["low_level_pct"]))
    return adjustment


def adjust_source(
    store: Store,
    actor: str,
    code: str,
    *,
    kind: str,
    litres: int,
    reason: str,
    at: str | None = None,
) -> dict[str, object]:
    clean_kind = validation.require_choice(kind, "kind", vocab_snowmaking.ADJUSTMENT_KINDS)
    amount = validation.require_int(
        litres, "litres", minimum=1, maximum=vocab_snowmaking.MAX_CAPACITY_LITRES
    )
    clean_reason = validation.require_text(reason, "reason", max_length=200)
    when = timeutil.parse_datetime(at, "at") if at else timeutil.now_utc()
    if when > timeutil.now_utc():
        raise ValidationError("at must not be in the future", code="date_in_future")
    with store.write_transaction():
        source = get_source(store.conn, code)
        return apply_adjustment(
            store,
            actor,
            source,
            kind=clean_kind,
            litres=amount,
            reason=clean_reason,
            at_stamp=timeutil.format_datetime(when),
        )
