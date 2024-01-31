"""Retail receiving: booking purchase-order deliveries onto the shelf.

retail_orders raises the order and its lines; this module
receives against them. Receipts may be partial, each books its
units at the cost actually paid with the variance against
expectation in exact cents, and over-receiving a line is
refused rather than quietly inflating stock."""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.retail_common import refuse
from ridgeward.retail_orders import get_order, order_lines
from ridgeward.retail_products import get_product
from ridgeward.retail_stock import move_stock
from ridgeward.store import Store
from ridgeward.vocab_retail import MAX_COST_CENTS, MAX_ORDER_QUANTITY


def receive_order(
    store: Store,
    actor: str,
    code: str,
    *,
    product_code: str,
    quantity: int,
    actual_unit_cost_cents: int | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Receive units against one line, in part or in full.

    Stock, the line's received count and actual cost, and the
    order's earned status land in one transaction. The receipt
    reports its own cost variance: actual less expected for
    exactly the units that arrived.
    """
    clean_quantity = validation.require_int(
        quantity, "quantity", minimum=1, maximum=MAX_ORDER_QUANTITY
    )
    actual_cost = (
        validation.require_int(
            actual_unit_cost_cents, "actual_unit_cost_cents", minimum=0, maximum=MAX_COST_CENTS
        )
        if actual_unit_cost_cents is not None
        else None
    )
    occurred = dc.moment(at, "at")
    with store.write_transaction():
        order = get_order(store.conn, code)
        if order["status"] == "received":
            refuse(f"purchase order {order['code']} is fully received", "order_received")
        product = get_product(store.conn, product_code)
        line_row = store.conn.execute(
            "SELECT * FROM retail_po_lines WHERE order_id = ? AND product_id = ?",
            (order["id"], product["id"]),
        ).fetchone()
        if line_row is None:
            refuse(
                f"purchase order {order['code']} has no line for {product['code']}",
                "po_line_not_found",
            )
        outstanding = int(line_row["quantity_ordered"]) - int(line_row["quantity_received"])
        if clean_quantity > outstanding:
            refuse(
                f"order {order['code']} awaits {outstanding} of {product['code']},"
                f"cannot receive {clean_quantity}",
                "receive_exceeds_ordered",
            )
        unit_cost = int(line_row["unit_cost_cents"]) if actual_cost is None else actual_cost
        variance = clean_quantity * (unit_cost - int(line_row["unit_cost_cents"]))
        move_stock(
            store,
            actor,
            product,
            "po_receive",
            clean_quantity,
            ref_code=str(order["code"]),
            occurred_text=timeutil.format_datetime(occurred),
        )
        store.conn.execute(
            "UPDATE retail_po_lines SET quantity_received = quantity_received + ?, "
            "received_cost_cents = received_cost_cents + ?, updated_at = ? WHERE id = ?",
            (clean_quantity, clean_quantity * unit_cost, timeutil.now_stamp(), line_row["id"]),
        )
        fresh = get_order(store.conn, code)
        earned = "received" if dc.num(fresh, "units_outstanding") == 0 else "partial"
        store.execute_audited(
            actor,
            "receive",
            "retail_purchase_order",
            records.record_id(order),
            "UPDATE retail_purchase_orders SET status = ?, updated_at = ? WHERE id = ?",
            (earned, timeutil.now_stamp(), order["id"]),
            {
                "code": order["code"],
                "product": product["code"],
                "quantity": clean_quantity,
                "cost_variance_cents": variance,
                "status": earned,
            },
        )
        fresh = get_order(store.conn, code)
        fresh["lines"] = order_lines(store.conn, records.record_id(fresh))
    fresh["received_product"] = product["code"]
    fresh["received_quantity"] = clean_quantity
    fresh["receipt_cost_cents"] = clean_quantity * unit_cost
    fresh["receipt_variance_cents"] = variance
    fresh["stock_units"] = get_product(store.conn, product_code)["stock_units"]
    return fresh
