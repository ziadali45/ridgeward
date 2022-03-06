"""Control-materials stock ledger with strict quantity arithmetic.

Every movement is recorded with its resulting balance, so the ledger can
be replayed and audited. Stock can never go negative: issuing or using
more than is on hand is refused inside the write transaction.
"""

from __future__ import annotations

import sqlite3

from ridgeward import audit, avalanche, records, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_datetime, now_utc, parse_datetime
from ridgeward.validation import (
    optional_text,
    require_choice,
    require_code,
    require_int,
    require_text,
)

_STOCK_FIELDS = (
    "id",
    "code",
    "kind",
    "name",
    "unit",
    "quantity_on_hand",
    "storage_location",
    "low_threshold",
    "low_stock",
)
_STOCK_SELECT = "SELECT *, (quantity_on_hand <= low_threshold) AS low_stock FROM material_stock "


def _stock_dict(row: sqlite3.Row) -> dict[str, object]:
    result = records.row_dict(row, _STOCK_FIELDS)
    result["low_stock"] = bool(result["low_stock"])
    return result


def get_stock(conn: sqlite3.Connection, code: str) -> dict[str, object]:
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
    clean_code = require_code(code, "material code")
    clean_kind = require_choice(kind, "kind", vocab.MATERIAL_KINDS)
    clean_name = require_text(name, "name", max_length=120)
    clean_unit = require_text(unit, "unit", max_length=20)
    clean_quantity = require_int(quantity_on_hand, "quantity_on_hand", minimum=0, maximum=1000000)
    clean_location = optional_text(storage_location, "storage_location", max_length=120)
    clean_threshold = require_int(low_threshold, "low_threshold", minimum=0, maximum=1000000)
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        records.ensure_code_available(
            store.conn, "material_stock", clean_code, "material stock", "duplicate_material_code"
        )
        cursor = store.conn.execute(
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
        new_id = int(cursor.lastrowid or 0)
        if clean_quantity:
            store.conn.execute(
                "INSERT INTO material_movements(stock_id, movement_kind, quantity, "
                "balance_after, mission_id, moved_at, recorded_by, note, created_at) "
                "VALUES (?, 'received', ?, ?, NULL, ?, ?, 'opening balance', ?)",
                (new_id, clean_quantity, clean_quantity, stamp, actor, stamp),
            )
        audit.record(
            store.conn,
            actor,
            "create",
            "material_stock",
            new_id,
            {"code": clean_code, "kind": clean_kind, "quantity": clean_quantity},
        )
    return get_stock(store.conn, clean_code)


def list_stock(
    conn: sqlite3.Connection, *, kind: str | None = None, low_only: bool = False
) -> list[dict[str, object]]:
    clean_kind = require_choice(kind, "kind", vocab.MATERIAL_KINDS) if kind else None
    rows = conn.execute(
        _STOCK_SELECT
        + "WHERE (? IS NULL OR kind = ?) AND (? = 0 OR quantity_on_hand <= low_threshold) "
        "ORDER BY code",
        (clean_kind, clean_kind, 1 if low_only else 0),
    ).fetchall()
    return [_stock_dict(row) for row in rows]


def record_movement(
    store: Store,
    actor: str,
    *,
    stock_code: str,
    movement_kind: str,
    quantity: int,
    mission_code: str | None = None,
    moved_at: str | None = None,
    note: str = "",
) -> dict[str, object]:
    clean_kind = require_choice(movement_kind, "movement_kind", vocab.MOVEMENT_KINDS)
    clean_quantity = require_int(quantity, "quantity", minimum=-1000000, maximum=1000000)
    if clean_kind == "adjusted":
        if clean_quantity == 0:
            raise ValidationError("an adjustment must change the balance", code="no_changes")
        delta = clean_quantity
    else:
        if clean_quantity <= 0:
            raise ValidationError(
                f"{clean_kind} quantity must be positive, got {clean_quantity}",
                code="out_of_range",
            )
        delta = vocab.MOVEMENT_SIGNS[clean_kind] * clean_quantity
    if clean_kind == "used" and mission_code is None:
        raise ValidationError(
            "used movements must name the mission they were used on", code="missing_field"
        )
    when = parse_datetime(moved_at, "moved_at") if moved_at else now_utc()
    if when > now_utc():
        raise ValidationError("moved_at must not be in the future", code="date_in_future")
    clean_note = optional_text(note, "note", max_length=1000)
    with store.write_transaction():
        stock = get_stock(store.conn, stock_code)
        mission_pk = (
            records.record_id(avalanche.get_mission(store.conn, mission_code))
            if mission_code
            else None
        )
        on_hand = int(str(stock["quantity_on_hand"]))
        balance_after = on_hand + delta
        if balance_after < 0:
            raise ConflictError(
                f"material {stock['code']} has {on_hand} on hand; "
                f"{clean_kind} of {clean_quantity} would take it to {balance_after}",
                code="insufficient_stock",
            )
        cursor = store.conn.execute(
            "INSERT INTO material_movements(stock_id, movement_kind, quantity, "
            "balance_after, mission_id, moved_at, recorded_by, note, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                records.record_id(stock),
                clean_kind,
                clean_quantity,
                balance_after,
                mission_pk,
                format_datetime(when),
                actor,
                clean_note,
                format_datetime(now_utc()),
            ),
        )
        new_id = int(cursor.lastrowid or 0)
        store.conn.execute(
            "UPDATE material_stock SET quantity_on_hand = ?, updated_at = ? WHERE id = ?",
            (balance_after, format_datetime(now_utc()), records.record_id(stock)),
        )
        audit.record(
            store.conn,
            actor,
            "movement",
            "material_stock",
            records.record_id(stock),
            {
                "code": stock["code"],
                "movement": clean_kind,
                "quantity": clean_quantity,
                "balance_after": balance_after,
            },
        )
    row = store.conn.execute(
        "SELECT mv.*, s.code AS stock_code, m.code AS mission_code "
        "FROM material_movements mv JOIN material_stock s ON s.id = mv.stock_id "
        "LEFT JOIN control_missions m ON m.id = mv.mission_id WHERE mv.id = ?",
        (new_id,),
    ).fetchone()
    return _movement_dict(row)


def _movement_dict(row: sqlite3.Row) -> dict[str, object]:
    fields = (
        "id",
        "stock_code",
        "movement_kind",
        "quantity",
        "balance_after",
        "mission_code",
        "moved_at",
        "recorded_by",
        "note",
    )
    return records.row_dict(row, fields)


def list_movements(
    conn: sqlite3.Connection, stock_code: str, *, limit: int = 200
) -> list[dict[str, object]]:
    stock = get_stock(conn, stock_code)
    clean_limit = require_int(limit, "limit", minimum=1, maximum=10000)
    rows = conn.execute(
        "SELECT mv.*, s.code AS stock_code, m.code AS mission_code "
        "FROM material_movements mv JOIN material_stock s ON s.id = mv.stock_id "
        "LEFT JOIN control_missions m ON m.id = mv.mission_id "
        "WHERE mv.stock_id = ? ORDER BY mv.moved_at, mv.id LIMIT ?",
        (records.record_id(stock), clean_limit),
    ).fetchall()
    return [_movement_dict(row) for row in rows]
