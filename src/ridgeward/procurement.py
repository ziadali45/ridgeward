"""Purchase orders and receiving for patrol equipment.

An order is drafted with priced lines, sent to the vendor, then received
against line by line. Receiving more than a line ordered is refused, an
order that has taken any delivery cannot be cancelled, and a receipt
carrying serial numbers registers one capital asset per serial in the
same transaction, so stock and the asset register can never disagree.
"""

from __future__ import annotations

import json

from ridgeward import records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_ORDER_FIELDS_TEXT = "id code vendor ordered_on expected_on status sent_on cancelled_on notes"
_ORDER_FIELDS: tuple[str, ...] = tuple(_ORDER_FIELDS_TEXT.split())
_LINE_FIELDS_TEXT = (
    "id line_number description kind quantity unit_cost_cents "
    "received_quantity outstanding_quantity line_total_cents received_cents"
)
_LINE_FIELDS: tuple[str, ...] = tuple(_LINE_FIELDS_TEXT.split())
_LINE_SELECT = (
    "SELECT l.*, ROW_NUMBER() OVER (ORDER BY l.id) AS line_number, "
    "l.quantity - l.received_quantity AS outstanding_quantity, "
    "l.quantity * l.unit_cost_cents AS line_total_cents, "
    "l.received_quantity * l.unit_cost_cents AS received_cents "
    "FROM purchase_order_lines l WHERE l.order_id = ? ORDER BY l.id"
)


def _order_lines(conn: records.Connection, order_id: int) -> list[dict[str, object]]:
    return records.list_rows(conn, _LINE_SELECT, (order_id,), _LINE_FIELDS)


def _enrich_order(order: dict[str, object], lines: list[dict[str, object]]) -> dict[str, object]:
    order["lines"] = lines
    order["ordered_cents"] = sum(int(str(line["line_total_cents"])) for line in lines)
    order["received_cents"] = sum(int(str(line["received_cents"])) for line in lines)
    order["outstanding_cents"] = int(str(order["ordered_cents"])) - int(
        str(order["received_cents"])
    )
    order["overdue"] = bool(
        order["status"] in ("sent", "partially_received")
        and order["expected_on"]
        and str(order["expected_on"]) < timeutil.format_date(timeutil.today_utc())
    )
    return order


def get_order(conn: records.Connection, code: str) -> dict[str, object]:
    order = records.code_getter(
        "SELECT * FROM purchase_orders WHERE code = ?",
        _ORDER_FIELDS,
        "purchase order",
        "purchase_order_not_found",
    )(conn, code)
    return _enrich_order(order, _order_lines(conn, records.record_id(order)))


def create_order(
    store: Store,
    actor: str,
    *,
    code: str,
    vendor: str,
    ordered_on: str | None = None,
    expected_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "purchase order code")
    clean_vendor = validation.require_text(vendor, "vendor", max_length=160)
    ordered = timeutil.parse_date(ordered_on, "ordered_on") if ordered_on else timeutil.today_utc()
    if ordered > timeutil.today_utc():
        raise ValidationError("ordered_on must not be in the future", code="date_in_future")
    expected = timeutil.parse_date(expected_on, "expected_on") if expected_on else None
    if expected is not None and expected < ordered:
        raise ValidationError(
            f"expected_on {timeutil.format_date(expected)} is before "
            f"ordered_on {timeutil.format_date(ordered)}",
            code="date_before_order",
        )
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        records.ensure_code_available(
            store.conn, "purchase_orders", clean_code, "purchase order", "duplicate_order_code"
        )
        store.insert_audited(
            actor,
            "create",
            "purchase_order",
            "INSERT INTO purchase_orders(code, vendor, ordered_on, expected_on, status, "
            "notes, created_at, updated_at) VALUES (?, ?, ?, ?, 'draft', ?, ?, ?)",
            (
                clean_code,
                clean_vendor,
                timeutil.format_date(ordered),
                timeutil.format_date(expected) if expected else None,
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "vendor": clean_vendor},
        )
    return get_order(store.conn, clean_code)


def add_line(
    store: Store,
    actor: str,
    *,
    order_code: str,
    description: str,
    kind: str,
    quantity: int,
    unit_cost_cents: int,
) -> dict[str, object]:
    clean_description = validation.require_text(description, "description", max_length=300)
    clean_kind = validation.require_choice(kind, "kind", vocab.EQUIPMENT_KINDS)
    clean_quantity = validation.require_int(quantity, "quantity", minimum=1, maximum=100_000)
    clean_cost = validation.require_int(
        unit_cost_cents, "unit_cost_cents", minimum=1, maximum=vocab.MAX_ASSET_COST_CENTS
    )
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        order = get_order(store.conn, order_code)
        if order["status"] != "draft":
            raise ConflictError(
                f"purchase order {order['code']} is {order['status']}; lines only change in draft",
                code="order_not_draft",
            )
        store.insert_audited(
            actor,
            "order_line",
            "purchase_order",
            "INSERT INTO purchase_order_lines(order_id, description, kind, quantity, "
            "unit_cost_cents, received_quantity, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, 0, ?, ?)",
            (
                order["id"],
                clean_description,
                clean_kind,
                clean_quantity,
                clean_cost,
                stamp,
                stamp,
            ),
            {
                "code": order["code"],
                "quantity": clean_quantity,
                "unit_cost_cents": clean_cost,
            },
        )
    return get_order(store.conn, order_code)


def list_orders(
    conn: records.Connection,
    *,
    status: str | None = None,
    vendor: str | None = None,
    overdue_only: bool = False,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.PURCHASE_ORDER_STATUSES)
    pattern = validation.search_pattern(vendor)
    today = timeutil.format_date(timeutil.today_utc())
    rows = records.list_rows(
        conn,
        "SELECT * FROM purchase_orders WHERE (? IS NULL OR status = ?) "
        "AND (? IS NULL OR vendor LIKE ? ESCAPE '\\') "
        "AND (? = 0 OR (status IN ('sent', 'partially_received') "
        "AND expected_on IS NOT NULL AND expected_on < ?)) "
        "ORDER BY ordered_on, code",
        (clean_status, clean_status, pattern, pattern, 1 if overdue_only else 0, today),
        _ORDER_FIELDS,
    )
    if not rows:
        return []
    # One batched line query for the whole page, grouped in Python;
    # listing orders must not degrade into a query per order.
    ids = [records.record_id(row) for row in rows]
    line_rows = conn.execute(
        "SELECT l.*, ROW_NUMBER() OVER (PARTITION BY l.order_id ORDER BY l.id) "
        "AS line_number, l.quantity - l.received_quantity AS outstanding_quantity, "
        "l.quantity * l.unit_cost_cents AS line_total_cents, "
        "l.received_quantity * l.unit_cost_cents AS received_cents "
        "FROM purchase_order_lines l "
        "WHERE l.order_id IN (SELECT value FROM json_each(?)) "
        "ORDER BY l.order_id, l.id",
        (json.dumps(ids),),
    ).fetchall()
    grouped: dict[int, list[dict[str, object]]] = {order_id: [] for order_id in ids}
    for line_row in line_rows:
        grouped[int(line_row["order_id"])].append(records.row_dict(line_row, _LINE_FIELDS))
    return [_enrich_order(row, grouped[records.record_id(row)]) for row in rows]


def advance_order(
    store: Store, actor: str, code: str, *, status: str, on: str | None = None
) -> dict[str, object]:
    target = validation.require_choice(status, "status", vocab.PURCHASE_ORDER_STATUSES)
    when = timeutil.parse_date(on, "on") if on else timeutil.today_utc()
    if when > timeutil.today_utc():
        raise ValidationError("on must not be in the future", code="date_in_future")
    with store.write_transaction():
        order = get_order(store.conn, code)
        if target not in ("sent", "cancelled"):
            raise ValidationError(
                f"purchase order status {target} is derived from receiving, not set directly",
                code="order_status_derived",
            )
        records.require_transition(
            vocab.PURCHASE_ORDER_TRANSITIONS, order, target, "purchase order", code
        )
        if when < timeutil.parse_stored_date(str(order["ordered_on"])):
            raise ValidationError(
                f"on {timeutil.format_date(when)} is before ordered_on {order['ordered_on']}",
                code="date_before_order",
            )
        lines = records.dict_list(order["lines"], "order lines")
        if target == "sent" and not lines:
            raise ValidationError(
                f"purchase order {order['code']} has no lines to send", code="order_empty"
            )
        received = sum(int(str(line["received_quantity"])) for line in lines)
        if target == "cancelled" and received:
            raise ConflictError(
                f"purchase order {order['code']} already received {received} unit(s) "
                "and cannot be cancelled",
                code="order_already_received",
            )
        column = "sent_on" if target == "sent" else "cancelled_on"
        store.execute_audited(
            actor,
            "order_advance",
            "purchase_order",
            records.record_id(order),
            f"UPDATE purchase_orders SET status = ?, {column} = ?, updated_at = ? WHERE id = ?",
            (target, timeutil.format_date(when), timeutil.now_stamp(), order["id"]),
            {"code": order["code"], "from": order["status"], "to": target},
        )
    return get_order(store.conn, code)
