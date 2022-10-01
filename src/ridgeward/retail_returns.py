"""Retail returns and exchanges against completed sales.

A return lands inside a whole-day window from completion, for
no more units than the sale actually sold and has not already
taken back. The refund is exact to the cent: units allocate
first-in-first-out across the sale's lines for that product and
each line refunds its cumulative pro-rata share of its exact
line total -- discount and tax included -- less what earlier
returns already refunded, so returning every unit refunds the
line total exactly, never a cent of rounding drift.

Restockable units go back on the shelf; damaged units are
booked as shrinkage at cost and never reach it. An exchange
rings the replacement at shelf price plus its tax, takes its
stock, and nets against the refund: a positive net is money
back to the customer, a negative net is money collected.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError
from ridgeward.retail_common import (
    create_coded,
    line_money,
    moment,
    num,
    ratio_round,
    require_reason,
)
from ridgeward.retail_products import get_product
from ridgeward.retail_sales import get_sale, sale_lines
from ridgeward.retail_stock import move_stock
from ridgeward.store import Store
from ridgeward.vocab_retail import (
    MAX_LINE_QUANTITY,
    PAYMENT_METHODS,
    RETURN_CONDITIONS,
    RETURN_WINDOW_DAYS,
)

_RETURN_SELECT = (
    "SELECT r.*, v.code AS sale_code, p.code AS product_code, "
    "x.code AS exchange_product_code FROM retail_returns r "
    "JOIN retail_sales v ON v.id = r.sale_id "
    "JOIN retail_products p ON p.id = r.product_id "
    "LEFT JOIN retail_products x ON x.id = r.exchange_product_id "
)
_RETURN_FIELDS_TEXT = (
    "id code sale_code product_code quantity condition refund_cents "
    "exchange_product_code exchange_quantity exchange_cents net_cents "
    "method reason returned_at notes"
)
_RETURN_FIELDS: tuple[str, ...] = tuple(_RETURN_FIELDS_TEXT.split())

get_return = records.code_getter(
    _RETURN_SELECT + "WHERE r.code = ?", _RETURN_FIELDS, "retail return", "return_not_found"
)


def list_returns(conn: sqlite3.Connection, sale_pk: int) -> list[dict[str, object]]:
    """One sale's returns and exchanges, oldest first."""
    rows = conn.execute(_RETURN_SELECT + "WHERE r.sale_id = ? ORDER BY r.id", (sale_pk,)).fetchall()
    return [records.row_dict(row, _RETURN_FIELDS) for row in rows]


def _cumulative_refund(lines: list[dict[str, object]], returned_units: int) -> int:
    """Exact refund for the first ``returned_units`` across lines.

    Each line contributes its pro-rata share of its exact total,
    rounded half up on the cumulative allocation, so the final
    unit of a line refunds whatever rounding the earlier units
    left behind.
    """
    remaining = returned_units
    refund = 0
    for line in lines:
        if remaining <= 0:
            break
        allocated = min(remaining, num(line, "quantity"))
        refund += ratio_round(num(line, "total_cents") * allocated, num(line, "quantity"))
        remaining -= allocated
    return refund


def create_return(
    store: Store,
    actor: str,
    *,
    code: str,
    sale_code: str,
    product_code: str,
    quantity: int,
    condition: str = "restockable",
    method: str = "card",
    reason: str | None = None,
    exchange_product_code: str | None = None,
    exchange_quantity: int = 0,
    returned_at: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "return code")
    clean_quantity = validation.require_int(
        quantity, "quantity", minimum=1, maximum=MAX_LINE_QUANTITY
    )
    clean_condition = validation.require_choice(condition, "condition", RETURN_CONDITIONS)
    clean_method = validation.require_choice(method, "method", PAYMENT_METHODS)
    clean_reason = require_reason(reason, "take a return")
    clean_exchange_qty = validation.require_int(
        exchange_quantity, "exchange_quantity", minimum=0, maximum=MAX_LINE_QUANTITY
    )
    if bool(exchange_product_code) != bool(clean_exchange_qty):
        raise ConflictError(
            "an exchange names both a product and a quantity",
            code="exchange_incomplete",
        )
    returned = moment(returned_at, "returned_at")
    with store.write_transaction():
        sale = get_sale(store.conn, sale_code)
        if sale["status"] != "completed":
            raise ConflictError(
                f"sale {sale['code']} is {sale['status']}; only completed sales take returns",
                code="sale_not_completed",
            )
        completed_day = timeutil.parse_stored_datetime(str(sale["completed_at"])).date()
        days_since = (returned.date() - completed_day).days
        if days_since < 0:
            raise ConflictError(
                f"return on {returned.date()} predates sale {sale['code']} "
                f"completed {completed_day}",
                code="return_before_sale",
            )
        if days_since > RETURN_WINDOW_DAYS:
            raise ConflictError(
                f"sale {sale['code']} completed {days_since} days ago, "
                f"outside the {RETURN_WINDOW_DAYS}-day return window",
                code="return_window_expired",
            )
        product = get_product(store.conn, product_code)
        lines = [
            line for line in sale_lines(store.conn, sale) if line["product_code"] == product["code"]
        ]
        sold = sum(num(line, "quantity") for line in lines)
        prior = store.conn.execute(
            "SELECT COALESCE(SUM(quantity), 0) AS units, "
            "COALESCE(SUM(refund_cents), 0) AS refunded FROM retail_returns "
            "WHERE sale_id = ? AND product_id = ?",
            (sale["id"], product["id"]),
        ).fetchone()
        prior_units, prior_refunded = int(prior["units"]), int(prior["refunded"])
        if clean_quantity > sold - prior_units:
            raise ConflictError(
                f"sale {sale['code']} sold {sold} of {product['code']} and "
                f"{prior_units} already returned; cannot return {clean_quantity}",
                code="return_exceeds_sold",
            )
        refund = _cumulative_refund(lines, prior_units + clean_quantity) - prior_refunded
        exchange_cents = 0
        exchange_pk: int | None = None
        if exchange_product_code:
            exchange = get_product(store.conn, exchange_product_code)
            if exchange["shop_code"] != sale["shop_code"]:
                raise ConflictError(
                    f"exchange product {exchange['code']} belongs to "
                    f"{exchange['shop_code']}, sale {sale['code']} is at {sale['shop_code']}",
                    code="product_wrong_shop",
                )
            if exchange["status"] != "active":
                raise ConflictError(
                    f"exchange product {exchange['code']} is discontinued",
                    code="product_discontinued",
                )
            exchange_cents = line_money(
                clean_exchange_qty,
                num(exchange, "price_cents"),
                num(exchange, "cost_cents"),
                0,
                num(exchange, "tax_bps"),
            )["total_cents"]
            exchange_pk = records.record_id(exchange)
            move_stock(
                store,
                actor,
                exchange,
                kind="exchange_out",
                delta_units=-clean_exchange_qty,
                reason=clean_reason,
                ref_code=clean_code,
                occurred_text=timeutil.format_datetime(returned),
            )
        create_coded(
            store,
            actor,
            table="retail_returns",
            entity="retail_return",
            label="retail return",
            duplicate_code="duplicate_return_code",
            code=clean_code,
            sql=(
                "INSERT INTO retail_returns(code, sale_id, product_id, quantity, "
                "condition, refund_cents, exchange_product_id, exchange_quantity, "
                "exchange_cents, net_cents, method, reason, returned_at, notes, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            ),
            values=(
                clean_code,
                sale["id"],
                product["id"],
                clean_quantity,
                clean_condition,
                refund,
                exchange_pk,
                clean_exchange_qty,
                exchange_cents,
                refund - exchange_cents,
                clean_method,
                clean_reason,
                timeutil.format_datetime(returned),
                validation.optional_text(notes, "notes"),
            ),
        )
        restockable = clean_condition == "restockable"
        move_stock(
            store,
            actor,
            product,
            kind="return_restock" if restockable else "damaged_return",
            delta_units=clean_quantity if restockable else 0,
            reason=clean_reason,
            ref_code=clean_code,
            occurred_text=timeutil.format_datetime(returned),
            cost_units=None if restockable else clean_quantity,
        )
    result = get_return(store.conn, clean_code)
    result["days_since_sale"] = days_since
    result["window_days_remaining"] = RETURN_WINDOW_DAYS - days_since
    result["stock_units"] = get_product(store.conn, product_code)["stock_units"]
    return result
