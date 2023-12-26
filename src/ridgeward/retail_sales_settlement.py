"""Retail sale settlement: taking payment and voiding a sale.

retail_sales opens a sale and builds its lines; this module
closes the money side -- payments against the exact total and
the void that returns every line to stock -- so the register
mechanics and the settlement rules each stay readable alone."""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.retail_common import refuse
from ridgeward.retail_products import get_product
from ridgeward.retail_sales import get_sale, require_open_sale, sale_lines
from ridgeward.retail_stock import move_stock
from ridgeward.store import Store
from ridgeward.vocab_retail import MAX_PAYMENT_CENTS, PAYMENT_METHODS


def pay_sale(
    store: Store,
    actor: str,
    code: str,
    *,
    method: str = "card",
    amount_cents: int,
    reference: str = "",
    paid_at: str | None = None,
) -> dict[str, object]:
    """Pay toward a sale; completion is earned when covered.

    A fully discounted sale with lines settles at zero on a
    zero-cent cash payment recorded like any other, so the
    receipt still shows how it closed.
    """
    amount = validation.require_int(
        amount_cents, "amount_cents", minimum=0, maximum=MAX_PAYMENT_CENTS
    )
    clean_method = validation.require_choice(method, "method", PAYMENT_METHODS)
    paid_moment = dc.moment(paid_at, "paid_at")
    with store.write_transaction():
        sale = get_sale(store.conn, code)
        require_open_sale(sale, "take payment")
        if dc.num(sale, "line_count") == 0:
            refuse(f"sale {sale['code']} has no lines to pay for", "sale_empty")
        balance = dc.num(sale, "balance_cents")
        if amount == 0 and balance > 0:
            refuse(f"sale {sale['code']} still owes {balance} cents", "payment_too_small")
        if clean_method != "cash" and amount > balance:
            refuse(
                f"{clean_method} payment {amount} exceeds balance {balance} on sale {sale['code']};"
                f"only cash makes change",
                "payment_exceeds_balance",
            )
        store.insert_audited(
            actor,
            "payment",
            "retail_sale_payment",
            "INSERT INTO retail_sale_payments(sale_id, method, amount_cents, "
            "reference, paid_at, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                sale["id"],
                clean_method,
                amount,
                validation.optional_text(reference, "reference", max_length=120),
                timeutil.format_datetime(paid_moment),
                timeutil.now_stamp(),
                timeutil.now_stamp(),
            ),
            {"sale": sale["code"], "method": clean_method, "amount_cents": amount},
        )
        fresh = get_sale(store.conn, code)
        if dc.num(fresh, "paid_cents") >= dc.num(fresh, "total_cents"):
            store.execute_audited(
                actor,
                "completed",
                "retail_sale",
                records.record_id(sale),
                "UPDATE retail_sales SET status = 'completed', completed_at = ?, "
                "updated_at = ? WHERE id = ?",
                (timeutil.format_datetime(paid_moment), timeutil.now_stamp(), sale["id"]),
                {
                    "code": sale["code"],
                    "total_cents": fresh["total_cents"],
                    "paid_cents": fresh["paid_cents"],
                    "change_cents": dc.num(fresh, "paid_cents") - dc.num(fresh, "total_cents"),
                },
            )
            fresh = get_sale(store.conn, code)
    fresh["payment_cents"] = amount
    fresh["payment_method"] = clean_method
    return fresh


def void_sale(
    store: Store, actor: str, code: str, *, reason: str | None = None, at: str | None = None
) -> dict[str, object]:
    """Void an open, unpaid sale and put every unit back.

    The reason is required and audited; once money has landed
    the sale must complete and any correction goes through a
    return, so the payment trail is never quietly unwound.
    """
    clean_reason = dc.require_reason(reason, "void a sale")
    occurred = dc.moment(at, "at")
    with store.write_transaction():
        sale = get_sale(store.conn, code)
        require_open_sale(sale, "be voided")
        if dc.num(sale, "paid_cents") > 0:
            refuse(
                f"sale {sale['code']} has {sale['paid_cents']} cents paid and cannot void",
                "sale_has_payments",
            )
        for line in sale_lines(store.conn, sale):
            product = get_product(store.conn, str(line["product_code"]))
            move_stock(
                store,
                actor,
                product,
                "void_restore",
                dc.num(line, "quantity"),
                reason=clean_reason,
                ref_code=str(sale["code"]),
                occurred_text=timeutil.format_datetime(occurred),
            )
        store.execute_audited(
            actor,
            "voided",
            "retail_sale",
            records.record_id(sale),
            "UPDATE retail_sales SET status = 'voided', void_reason = ?, "
            "completed_at = ?, updated_at = ? WHERE id = ?",
            (clean_reason, timeutil.format_datetime(occurred), timeutil.now_stamp(), sale["id"]),
            {"code": sale["code"], "reason": clean_reason, "units": sale["units"]},
        )
    return get_sale(store.conn, code)
