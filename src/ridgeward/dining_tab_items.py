"""Dining tab items and tab children.

dining_tabs opens and lists tabs; this module adds items
to a tab and reads its lines, adjustments, and payments."""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.dining_menu_items import get_item
from ridgeward.dining_tabs import get_tab, require_open_tab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.vocab_dining import MAX_LINE_QUANTITY

_LINE_FIELDS_TEXT = "id tab_code item_code item_name quantity unit_price_cents line_total_cents"


_LINE_FIELDS: tuple[str, ...] = tuple(_LINE_FIELDS_TEXT.split())


_ADJUSTMENT_FIELDS_TEXT = "id tab_code kind amount_cents reason at"


_ADJUSTMENT_FIELDS: tuple[str, ...] = tuple(_ADJUSTMENT_FIELDS_TEXT.split())


_PAYMENT_FIELDS_TEXT = "id tab_code method amount_cents reference paid_at"


_PAYMENT_FIELDS: tuple[str, ...] = tuple(_PAYMENT_FIELDS_TEXT.split())


_TAB_CHILDREN: dict[str, tuple[str, tuple[str, ...]]] = {
    "lines": ("dining_tab_lines", _LINE_FIELDS),
    "adjustments": ("dining_tab_adjustments", _ADJUSTMENT_FIELDS),
    "payments": ("dining_tab_payments", _PAYMENT_FIELDS),
}


def tab_children(conn: records.Connection, tab_pk: int, kind: str) -> list[dict[str, object]]:
    """One tab's lines, adjustments, or payments, oldest first."""
    table, fields = _TAB_CHILDREN[kind]
    rows = conn.execute(
        f"SELECT c.*, t.code AS tab_code FROM {table} c "
        "JOIN dining_tabs t ON t.id = c.tab_id WHERE c.tab_id = ? ORDER BY c.id",
        (tab_pk,),
    ).fetchall()
    return [records.row_dict(row, fields) for row in rows]


def add_tab_item(
    store: Store,
    actor: str,
    *,
    tab_code: str,
    item_code: str,
    quantity: int = 1,
) -> dict[str, object]:
    """Order an item onto an open tab at today's menu price.

    Ordering the same item again at the same price grows the
    existing line; ordering it after a reprice starts a second line
    at the new price, so the bill shows both prices honestly.
    """
    clean_quantity = validation.require_int(
        quantity, "quantity", minimum=1, maximum=MAX_LINE_QUANTITY
    )
    with store.write_transaction():
        tab = get_tab(store.conn, tab_code)
        require_open_tab(tab, "take new items")
        item = get_item(store.conn, item_code)
        if item["venue_code"] != tab["venue_code"]:
            raise ConflictError(
                f"item {item['code']} belongs to {item['venue_code']}, "
                f"tab {tab['code']} is at {tab['venue_code']}",
                code="item_wrong_venue",
            )
        if not item["available"]:
            raise ConflictError(
                f"item {item['code']} is 86'd at {item['venue_code']}",
                code="item_unavailable",
            )
        unit_price = dc.num(item, "price_cents")
        existing = store.conn.execute(
            "SELECT id, quantity FROM dining_tab_lines "
            "WHERE tab_id = ? AND item_id = ? AND unit_price_cents = ?",
            (tab["id"], item["id"], unit_price),
        ).fetchone()
        if existing is not None:
            new_quantity = int(existing["quantity"]) + clean_quantity
            if new_quantity > MAX_LINE_QUANTITY:
                raise ValidationError(
                    f"line quantity {new_quantity} exceeds {MAX_LINE_QUANTITY}",
                    code="out_of_range",
                )
            store.conn.execute(
                "UPDATE dining_tab_lines SET quantity = ?, line_total_cents = ?, "
                "updated_at = ? WHERE id = ?",
                (new_quantity, new_quantity * unit_price, timeutil.now_stamp(), existing["id"]),
            )
            line_pk = int(existing["id"])
            store.audit(
                actor,
                "update",
                "dining_tab_line",
                line_pk,
                {"tab": tab["code"], "item": item["code"], "quantity": new_quantity},
            )
        else:
            line_pk = store.insert_audited(
                actor,
                "create",
                "dining_tab_line",
                "INSERT INTO dining_tab_lines(tab_id, item_id, item_code, item_name, "
                "quantity, unit_price_cents, line_total_cents, created_at, "
                "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    tab["id"],
                    item["id"],
                    item["code"],
                    item["name"],
                    clean_quantity,
                    unit_price,
                    clean_quantity * unit_price,
                    timeutil.now_stamp(),
                    timeutil.now_stamp(),
                ),
                {"tab": tab["code"], "item": item["code"], "quantity": clean_quantity},
            )
        row = store.conn.execute(
            "SELECT l.*, t.code AS tab_code FROM dining_tab_lines l "
            "JOIN dining_tabs t ON t.id = l.tab_id WHERE l.id = ?",
            (line_pk,),
        ).fetchone()
        line = records.row_dict(row, _LINE_FIELDS)
        fresh = get_tab(store.conn, str(tab["code"]))
    line["tab_subtotal_cents"] = fresh["subtotal_cents"]
    line["tab_total_cents"] = fresh["total_cents"]
    line["tab_balance_cents"] = fresh["balance_cents"]
    return line
