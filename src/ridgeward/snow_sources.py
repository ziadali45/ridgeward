"""Water sources: reservoirs and their levels.

Audited level adjustments live in ``snow_source_adjustments``;
the source view here states capacity, level, and adjustment
totals so a low source is visible before a run is planned.
"""

from __future__ import annotations

from ridgeward import records, snowmaking_common, validation, vocab_snowmaking
from ridgeward.errors import ValidationError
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
_SOURCE_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code name capacity_litres level_litres refill_lpm low_level_pct "
    "adjustments_total total_drawn_litres total_refilled_litres notes"
)


def _source_dict(row: records.Row) -> dict[str, object]:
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


def get_source(conn: records.Connection, code: str) -> dict[str, object]:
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
    with store.write_transaction():
        records.ensure_code_available(
            store.conn, "snow_sources", clean_code, "water source", "duplicate_source_code"
        )
        store.insert_stamped(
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
            ),
            {"code": clean_code, "capacity_litres": capacity},
        )
    return get_source(store.conn, clean_code)


def list_sources(
    conn: records.Connection, *, low_only: bool = False, search: str | None = None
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
