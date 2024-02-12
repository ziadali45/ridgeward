"""Retail purchase order lines.

A line states what one order buys from its supplier, in exact
cents, against the product register. Suppliers, order opening,
and listing stay in retail_orders."""

from __future__ import annotations

from ridgeward import records, timeutil, validation
from ridgeward.retail_common import refuse
from ridgeward.retail_orders import get_order, order_lines
from ridgeward.retail_products import get_product
from ridgeward.store import Store
from ridgeward.vocab_retail import (
    MAX_COST_CENTS,
    MAX_ORDER_QUANTITY,
)


def add_order_line(
    store: Store,
    actor: str,
    *,
    order_code: str,
    product_code: str,
    quantity: int,
    unit_cost_cents: int,
) -> dict[str, object]:
    """Add a line to an open order at its expected unit cost.

    The same product again at the same expected cost grows the
    line; at a different cost it is refused, because receipts
    name a product and must know which expectation they vary
    against. Once receiving starts the order is partial and its
    lines are fixed history.
    """
    clean_quantity = validation.require_int(
        quantity, "quantity", minimum=1, maximum=MAX_ORDER_QUANTITY
    )
    clean_cost = validation.require_int(
        unit_cost_cents, "unit_cost_cents", minimum=0, maximum=MAX_COST_CENTS
    )
    with store.write_transaction():
        order = get_order(store.conn, order_code)
        if order["status"] != "open":
            refuse(
                f"purchase order {order['code']} is {order['status']} and takes no new lines",
                "order_not_open",
            )
        product = get_product(store.conn, product_code)
        if product["shop_code"] != order["shop_code"]:
            refuse(
                f"product {product['code']} belongs to {product['shop_code']},"
                f"order {order['code']} is for {order['shop_code']}",
                "product_wrong_shop",
            )
        if product["status"] != "active":
            refuse(
                f"product {product['code']} is discontinued and cannot be ordered",
                "product_discontinued",
            )
        existing = store.conn.execute(
            "SELECT id, quantity_ordered, unit_cost_cents FROM retail_po_lines "
            "WHERE order_id = ? AND product_id = ?",
            (order["id"], product["id"]),
        ).fetchone()
        if existing is not None and int(existing["unit_cost_cents"]) != clean_cost:
            refuse(
                f"order {order['code']} already expects {product['code']} "
                f"at {existing['unit_cost_cents']} cents,"
                f"not {clean_cost}",
                "po_line_cost_conflict",
            )
        if existing is not None:
            merged = int(existing["quantity_ordered"]) + clean_quantity
            if merged > MAX_ORDER_QUANTITY:
                refuse(
                    f"ordered quantity {merged} exceeds {MAX_ORDER_QUANTITY}",
                    "line_quantity_exceeded",
                )
            store.execute_audited(
                actor,
                "update",
                "retail_po_line",
                int(existing["id"]),
                "UPDATE retail_po_lines SET quantity_ordered = ?, updated_at = ? WHERE id = ?",
                (merged, timeutil.now_stamp(), existing["id"]),
                {"order": order["code"], "product": product["code"], "quantity": merged},
            )
        else:
            store.insert_audited(
                actor,
                "create",
                "retail_po_line",
                "INSERT INTO retail_po_lines(order_id, product_id, quantity_ordered, "
                "unit_cost_cents, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    order["id"],
                    product["id"],
                    clean_quantity,
                    clean_cost,
                    timeutil.now_stamp(),
                    timeutil.now_stamp(),
                ),
                {"order": order["code"], "product": product["code"], "quantity": clean_quantity},
            )
        fresh = get_order(store.conn, order_code)
        fresh["lines"] = order_lines(store.conn, records.record_id(fresh))
    return fresh
