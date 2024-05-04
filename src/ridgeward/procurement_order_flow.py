"""Purchase order listing and status flow.

Split from procurement: drafting an order and its lines
stay there; listing orders with batched lines and the
send/cancel transitions live here.
"""

from __future__ import annotations

import json

from ridgeward import records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.procurement import _LINE_FIELDS, _ORDER_FIELDS, _enrich_order, get_order
from ridgeward.store import Store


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
