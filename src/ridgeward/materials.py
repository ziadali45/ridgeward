"""Control-materials stock register with strict quantity arithmetic.

Movements live in ``materials_movements``; this module states
what a stock row looks like and creates and lists stock lines.

Every movement is recorded with its resulting balance, so the ledger can
be replayed and audited. Stock can never go negative: issuing or using
more than is on hand is refused inside the write transaction.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab
from ridgeward.store import Store

_STOCK_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code kind name unit quantity_on_hand storage_location low_threshold low_stock"
)
_STOCK_SELECT = "SELECT *, (quantity_on_hand <= low_threshold) AS low_stock FROM material_stock "


def _stock_dict(row: records.Row) -> dict[str, object]:
    result = records.row_dict(row, _STOCK_FIELDS)
    result["low_stock"] = bool(result["low_stock"])
    return result


def get_stock(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _STOCK_SELECT + "WHERE code = ?", code, "material stock", "material_not_found"
    )
    return _stock_dict(row)


def create_stock(
    store: Store,
    actor: str,
    *,
    code: str,
    kind: str,
    name: str,
    unit: str = "each",
    quantity_on_hand: int = 0,
    storage_location: str = "",
    low_threshold: int = 0,
) -> dict[str, object]:
    clean_code = validation.require_code(code, "material code")
    clean_kind = validation.require_choice(kind, "kind", vocab.MATERIAL_KINDS)
    clean_name = validation.require_text(name, "name", max_length=120)
    clean_unit = validation.require_text(unit, "unit", max_length=20)
    clean_quantity = validation.require_int(
        quantity_on_hand, "quantity_on_hand", minimum=0, maximum=1000000
    )
    clean_location = validation.optional_text(storage_location, "storage_location", max_length=120)
    clean_threshold = validation.require_int(
        low_threshold, "low_threshold", minimum=0, maximum=1000000
    )
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        records.ensure_code_available(
            store.conn, "material_stock", clean_code, "material stock", "duplicate_material_code"
        )
        new_id = records.insert(
            store.conn,
            "INSERT INTO material_stock(code, kind, name, unit, quantity_on_hand, "
            "storage_location, low_threshold, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_kind,
                clean_name,
                clean_unit,
                clean_quantity,
                clean_location,
                clean_threshold,
                stamp,
                stamp,
            ),
        )
        if clean_quantity:
            store.conn.execute(
                "INSERT INTO material_movements(stock_id, movement_kind, quantity, "
                "balance_after, mission_id, moved_at, recorded_by, note, created_at) "
                "VALUES (?, 'received', ?, ?, NULL, ?, ?, 'opening balance', ?)",
                (new_id, clean_quantity, clean_quantity, stamp, actor, stamp),
            )
        store.audit(
            actor,
            "create",
            "material_stock",
            new_id,
            {"code": clean_code, "kind": clean_kind, "quantity": clean_quantity},
        )
    return get_stock(store.conn, clean_code)


def list_stock(
    conn: records.Connection, *, kind: str | None = None, low_only: bool = False
) -> list[dict[str, object]]:
    clean_kind = validation.optional_choice(kind, "kind", vocab.MATERIAL_KINDS)
    rows = conn.execute(
        _STOCK_SELECT
        + "WHERE (? IS NULL OR kind = ?) AND (? = 0 OR quantity_on_hand <= low_threshold) "
        "ORDER BY code",
        (clean_kind, clean_kind, 1 if low_only else 0),
    ).fetchall()
    return [_stock_dict(row) for row in rows]
