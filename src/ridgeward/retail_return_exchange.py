"""Retail return exchanges: ringing the replacement leg.

Split from ``retail_return_create``, which keeps the window,
refund allocation, and restock. An exchange rings the
replacement at shelf price plus its tax, takes its stock in
the same transaction as the return, and nets against the
refund: a positive net is money back to the customer, a
negative net is money collected at the till.
"""

from __future__ import annotations

from datetime import datetime

from ridgeward import dining_common as dc
from ridgeward import records
from ridgeward.retail_common import line_money, refuse
from ridgeward.retail_products import get_product
from ridgeward.retail_stock import move_stock
from ridgeward.store import Store
from ridgeward.timeutil import format_datetime


def ring_exchange(
    store: Store,
    actor: str,
    sale: dict[str, object],
    *,
    exchange_product_code: str | None,
    exchange_quantity: int,
    reason: str,
    return_code: str,
    returned: datetime,
) -> tuple[int, int | None]:
    """Ring an exchange replacement; return (cents, product id).

    No exchange named means no cents and no product, so the
    caller can net the result against the refund either way.
    The replacement must be an active product of the sale's
    own shop, and its stock leaves as ``exchange_out``.
    """
    exchange_cents = 0
    exchange_pk: int | None = None
    if exchange_product_code:
        exchange = get_product(store.conn, exchange_product_code)
        if exchange["shop_code"] != sale["shop_code"]:
            refuse(
                f"exchange product {exchange['code']} belongs to {exchange['shop_code']},"
                f"sale {sale['code']} is at {sale['shop_code']}",
                "product_wrong_shop",
            )
        if exchange["status"] != "active":
            refuse(
                f"exchange product {exchange['code']} is discontinued", "product_discontinued"
            )
        exchange_cents = line_money(
            exchange_quantity,
            dc.num(exchange, "price_cents"),
            dc.num(exchange, "cost_cents"),
            0,
            dc.num(exchange, "tax_bps"),
        )["total_cents"]
        exchange_pk = records.record_id(exchange)
        move_stock(
            store,
            actor,
            exchange,
            "exchange_out",
            -exchange_quantity,
            reason=reason,
            ref_code=return_code,
            occurred_text=format_datetime(returned),
        )
    return exchange_cents, exchange_pk
