"""Retail sale lines at the till.

A line snapshots the product code, name, category, shelf price,
unit cost, and tax rate, and takes its stock off the shelf as
it is rung up. Opening, listing, payment, and voiding stay in
retail_sales and retail_sales_settlement."""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import timeutil, validation
from ridgeward.retail_common import refuse
from ridgeward.retail_products import get_product
from ridgeward.retail_sales import get_sale, require_open_sale, sale_lines
from ridgeward.retail_stock import move_stock
from ridgeward.store import Store
from ridgeward.vocab_retail import (
    MAX_LINE_QUANTITY,
)


def add_sale_line(
    store: Store,
    actor: str,
    *,
    sale_code: str,
    product_code: str,
    quantity: int = 1,
    at: str | None = None,
) -> dict[str, object]:
    """Ring a product onto an open sale at today's shelf price.

    Stock leaves the shelf now, in the same transaction, so two
    tills cannot sell the same last unit. Ringing the same
    product again at the same snapshot grows the existing line;
    after a reprice it starts a second line at the new price.
    """
    clean_quantity = validation.require_int(
        quantity, "quantity", minimum=1, maximum=MAX_LINE_QUANTITY
    )
    occurred = dc.moment(at, "at")
    with store.write_transaction():
        sale = get_sale(store.conn, sale_code)
        require_open_sale(sale, "take new lines")
        product = get_product(store.conn, product_code)
        if product["shop_code"] != sale["shop_code"]:
            refuse(
                f"product {product['code']} belongs to {product['shop_code']},"
                f"sale {sale['code']} is at {sale['shop_code']}",
                "product_wrong_shop",
            )
        if product["status"] != "active":
            refuse(
                f"product {product['code']} is discontinued at {product['shop_code']}",
                "product_discontinued",
            )
        move_stock(
            store,
            actor,
            product,
            "sale",
            -clean_quantity,
            ref_code=str(sale["code"]),
            occurred_text=timeutil.format_datetime(occurred),
        )
        existing = store.conn.execute(
            "SELECT id, quantity FROM retail_sale_lines WHERE sale_id = ? "
            "AND product_id = ? AND unit_price_cents = ? AND unit_cost_cents = ? "
            "AND tax_bps = ?",
            (
                sale["id"],
                product["id"],
                product["price_cents"],
                product["cost_cents"],
                product["tax_bps"],
            ),
        ).fetchone()
        if existing is not None:
            merged = int(existing["quantity"]) + clean_quantity
            if merged > MAX_LINE_QUANTITY:
                refuse(
                    f"line quantity {merged} exceeds {MAX_LINE_QUANTITY}", "line_quantity_exceeded"
                )
            store.conn.execute(
                "UPDATE retail_sale_lines SET quantity = ?, updated_at = ? WHERE id = ?",
                (merged, timeutil.now_stamp(), existing["id"]),
            )
            line_pk = int(existing["id"])
            store.audit(
                actor,
                "update",
                "retail_sale_line",
                line_pk,
                {"sale": sale["code"], "product": product["code"], "quantity": merged},
            )
        else:
            line_pk = store.insert_audited(
                actor,
                "create",
                "retail_sale_line",
                "INSERT INTO retail_sale_lines(sale_id, product_id, product_code, "
                "product_name, category, quantity, unit_price_cents, "
                "unit_cost_cents, tax_bps, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    sale["id"],
                    product["id"],
                    product["code"],
                    product["name"],
                    product["category"],
                    clean_quantity,
                    product["price_cents"],
                    product["cost_cents"],
                    product["tax_bps"],
                    timeutil.now_stamp(),
                    timeutil.now_stamp(),
                ),
                {"sale": sale["code"], "product": product["code"], "quantity": clean_quantity},
            )
        fresh = get_sale(store.conn, str(sale["code"]))
        line = next(item for item in sale_lines(store.conn, fresh) if item["id"] == line_pk)
    line["sale_total_cents"] = fresh["total_cents"]
    line["sale_balance_cents"] = fresh["balance_cents"]
    line["stock_units"] = get_product(store.conn, product_code)["stock_units"]
    return line
