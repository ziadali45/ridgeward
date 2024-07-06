"""Water source adjustments: every level change, audited.

Split from snow_sources, which keeps the reservoirs themselves.
Every level change is an adjustment row with a reason: a manual
draw or refill through ``source-adjust``, or the draw a completed
production run makes. The level can never go negative or over
capacity, and a run that needs more water than the source holds
is refused before anything is written.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab_snowmaking
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.snow_sources import get_source
from ridgeward.store import Store

_ADJUSTMENT_SELECT = (
    "SELECT a.*, s.code AS source_code, r.code AS run_code "
    "FROM snow_source_adjustments a JOIN snow_sources s ON s.id = a.source_id "
    "LEFT JOIN snow_runs r ON r.id = a.run_id "
)
_ADJUSTMENT_FIELDS: tuple[str, ...] = records.field_tuple(
    "id source_code run_code kind litres reason at level_after_litres"
)


def list_adjustments(conn: records.Connection, source_code: str) -> list[dict[str, object]]:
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
    adjustment_id = store.insert_stamped(
        actor,
        kind,
        "snow_source_adjustment",
        "INSERT INTO snow_source_adjustments(source_id, run_id, kind, litres, "
        "reason, at, level_after_litres, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (source["id"], run_id, kind, litres, reason, at_stamp, new_level),
        {"source": source["code"], "litres": litres, "level_after_litres": new_level},
        stamp=stamp,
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
