"""Control-materials movements: the stock ledger entries.

Split from ``materials``, which keeps the stock register.
Every movement is recorded with its resulting balance, so
the ledger can be replayed and audited; stock can never go
negative, because issuing or using more than is on hand is
refused inside the write transaction. A movement tied to a
control mission names that mission on the entry.
"""

from __future__ import annotations

from ridgeward import avalanche, records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.materials import get_stock
from ridgeward.store import Store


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
    clean_kind = validation.require_choice(movement_kind, "movement_kind", vocab.MOVEMENT_KINDS)
    clean_quantity = validation.require_int(quantity, "quantity", minimum=-1000000, maximum=1000000)
    if clean_kind == "adjusted":
        if clean_quantity == 0:
            raise ValidationError("an adjustment must change the balance", code="no_changes")
        delta = clean_quantity
    else:
        if clean_quantity <= 0:
            raise ValidationError(
                f"{clean_kind} quantity must be positive, got {clean_quantity}", code="out_of_range"
            )
        delta = vocab.MOVEMENT_SIGNS[clean_kind] * clean_quantity
    if clean_kind == "used" and mission_code is None:
        raise ValidationError(
            "used movements must name the mission they were used on", code="missing_field"
        )
    when = timeutil.parse_datetime(moved_at, "moved_at") if moved_at else timeutil.now_utc()
    if when > timeutil.now_utc():
        raise ValidationError("moved_at must not be in the future", code="date_in_future")
    clean_note = validation.optional_text(note, "note", max_length=1000)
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
        new_id = store.insert_and_update(
            actor,
            "movement",
            "material_stock",
            records.record_id(stock),
            "INSERT INTO material_movements(stock_id, movement_kind, quantity, "
            "balance_after, mission_id, moved_at, recorded_by, note, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                records.record_id(stock),
                clean_kind,
                clean_quantity,
                balance_after,
                mission_pk,
                timeutil.format_datetime(when),
                actor,
                clean_note,
                timeutil.now_stamp(),
            ),
            "UPDATE material_stock SET quantity_on_hand = ?, updated_at = ? WHERE id = ?",
            (balance_after, timeutil.now_stamp(), records.record_id(stock)),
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


_MOVEMENT_FIELDS: tuple[str, ...] = records.field_tuple(
    "id stock_code movement_kind quantity balance_after mission_code moved_at recorded_by note"
)


_movement_dict = records.row_mapper(_MOVEMENT_FIELDS)


def list_movements(
    conn: records.Connection, stock_code: str, *, limit: int = 200
) -> list[dict[str, object]]:
    stock = get_stock(conn, stock_code)
    clean_limit = validation.require_int(limit, "limit", minimum=1, maximum=10000)
    rows = conn.execute(
        "SELECT mv.*, s.code AS stock_code, m.code AS mission_code "
        "FROM material_movements mv JOIN material_stock s ON s.id = mv.stock_id "
        "LEFT JOIN control_missions m ON m.id = mv.mission_id "
        "WHERE mv.stock_id = ? ORDER BY mv.id LIMIT ?",
        (records.record_id(stock), clean_limit),
    ).fetchall()
    return [_movement_dict(row) for row in rows]
