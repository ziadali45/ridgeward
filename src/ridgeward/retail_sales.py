"""Retail sales: the till, its lines, payments, and voids.

A sale opens at an open shop with a whole-percent discount under
a hard cap; past the staff rate the discount states why. Lines
snapshot the product code, name, category, shelf price, unit
cost, and tax rate at the till, and take their stock off the
shelf as they are rung up, so a line the shelf cannot cover is
refused and stock never goes negative. Discount comes off
before tax, both rounded half up per line in exact cents.

``completed`` is earned, never declared: a sale completes only
when its payments cover its total. Cash may overpay and the
change is recorded; card, gift card, and room charge may not
exceed the balance, because there is no till drawer to make
change from. A void restores every line's stock and is refused
once any payment has landed.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError
from ridgeward.retail_common import (
    create_coded,
    line_money,
    list_params,
    margin_bps,
    moment,
    num,
    require_reason,
)
from ridgeward.retail_products import get_product
from ridgeward.retail_shops import get_shop
from ridgeward.retail_stock import move_stock
from ridgeward.store import Store
from ridgeward.vocab_retail import (
    MAX_DISCOUNT_PCT,
    MAX_LINE_QUANTITY,
    MAX_PAYMENT_CENTS,
    PAYMENT_METHODS,
    SALE_STATUSES,
    STAFF_DISCOUNT_PCT,
)

_SALE_SELECT = (
    "SELECT v.*, s.code AS shop_code, "
    "(SELECT COALESCE(SUM(p.amount_cents), 0) FROM retail_sale_payments p "
    "WHERE p.sale_id = v.id) AS paid_cents, "
    "(SELECT COUNT(*) FROM retail_sale_lines l WHERE l.sale_id = v.id) AS line_count, "
    "(SELECT COALESCE(SUM(l.quantity), 0) FROM retail_sale_lines l "
    "WHERE l.sale_id = v.id) AS units, "
    "(SELECT COALESCE(SUM(r.refund_cents), 0) FROM retail_returns r "
    "WHERE r.sale_id = v.id) AS refunded_cents, "
    "(SELECT COUNT(*) FROM retail_returns r WHERE r.sale_id = v.id) AS returns_count "
    "FROM retail_sales v JOIN retail_shops s ON s.id = v.shop_id "
)
_SALE_FIELDS_TEXT = (
    "id code shop_code customer_name status discount_pct discount_reason "
    "opened_at completed_at void_reason paid_cents line_count units "
    "refunded_cents returns_count notes"
)
_SALE_FIELDS: tuple[str, ...] = tuple(_SALE_FIELDS_TEXT.split())
_LINE_FIELDS_TEXT = (
    "id sale_code product_code product_name category quantity "
    "unit_price_cents unit_cost_cents tax_bps"
)
_LINE_FIELDS: tuple[str, ...] = tuple(_LINE_FIELDS_TEXT.split())
_PAYMENT_FIELDS_TEXT = "id sale_code method amount_cents reference paid_at"
_PAYMENT_FIELDS: tuple[str, ...] = tuple(_PAYMENT_FIELDS_TEXT.split())
_MONEY_KEYS = (
    "gross_cents",
    "discount_cents",
    "taxable_cents",
    "tax_cents",
    "total_cents",
    "cost_cents",
    "margin_cents",
)


def _line_dict(row: sqlite3.Row, discount_pct: int) -> dict[str, object]:
    line = records.row_dict(row, _LINE_FIELDS)
    line.update(
        line_money(
            num(line, "quantity"),
            num(line, "unit_price_cents"),
            num(line, "unit_cost_cents"),
            discount_pct,
            num(line, "tax_bps"),
        )
    )
    return line


def sale_lines(conn: sqlite3.Connection, sale: dict[str, object]) -> list[dict[str, object]]:
    """One sale's lines with exact per-line money, oldest first."""
    rows = conn.execute(
        "SELECT l.*, v.code AS sale_code FROM retail_sale_lines l "
        "JOIN retail_sales v ON v.id = l.sale_id WHERE l.sale_id = ? ORDER BY l.id",
        (sale["id"],),
    ).fetchall()
    return [_line_dict(row, num(sale, "discount_pct")) for row in rows]


def _finish_sale(sale: dict[str, object], lines: list[dict[str, object]]) -> dict[str, object]:
    for key in _MONEY_KEYS:
        sale[key] = sum(num(line, key) for line in lines)
    paid, total = num(sale, "paid_cents"), num(sale, "total_cents")
    sale["balance_cents"] = max(0, total - paid)
    sale["change_cents"] = max(0, paid - total) if sale["status"] == "completed" else 0
    sale["margin_bps"] = margin_bps(num(sale, "margin_cents"), num(sale, "taxable_cents"))
    sale["net_total_cents"] = total - num(sale, "refunded_cents")
    return sale


def get_sale(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _SALE_SELECT + "WHERE v.code = ?", code, "sale", "sale_not_found"
    )
    sale = records.row_dict(row, _SALE_FIELDS)
    return _finish_sale(sale, sale_lines(conn, sale))


def require_open_sale(sale: dict[str, object], action: str) -> None:
    if sale["status"] != "open":
        raise ConflictError(
            f"sale {sale['code']} is {sale['status']} and cannot {action}",
            code="sale_not_open",
        )


def open_sale(
    store: Store,
    actor: str,
    *,
    code: str,
    shop_code: str,
    customer_name: str = "",
    discount_pct: int = 0,
    discount_reason: str | None = None,
    opened_at: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "sale code")
    discount = validation.require_int(
        discount_pct, "discount_pct", minimum=0, maximum=MAX_DISCOUNT_PCT
    )
    reason = (
        require_reason(discount_reason, f"discount {discount} percent")
        if discount > STAFF_DISCOUNT_PCT
        else validation.optional_text(discount_reason, "discount_reason", max_length=300)
    )
    opened = moment(opened_at, "opened_at")
    with store.write_transaction():
        shop = get_shop(store.conn, shop_code)
        if shop["status"] != "open":
            raise ConflictError(
                f"shop {shop['code']} is {shop['status']} and opens no sales",
                code="shop_not_open",
            )
        create_coded(
            store,
            actor,
            table="retail_sales",
            entity="retail_sale",
            label="retail sale",
            duplicate_code="duplicate_sale_code",
            code=clean_code,
            sql=(
                "INSERT INTO retail_sales(code, shop_id, customer_name, status, "
                "discount_pct, discount_reason, opened_at, notes, created_at, "
                "updated_at) VALUES (?, ?, ?, 'open', ?, ?, ?, ?, ?, ?)"
            ),
            values=(
                clean_code,
                records.record_id(shop),
                validation.optional_text(customer_name, "customer_name", max_length=160),
                discount,
                reason,
                timeutil.format_datetime(opened),
                validation.optional_text(notes, "notes"),
            ),
        )
    return get_sale(store.conn, clean_code)


def list_sales(
    conn: sqlite3.Connection,
    *,
    shop_code: str | None = None,
    status: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    shop_pk = records.record_id(get_shop(conn, shop_code)) if shop_code else None
    clean_status = validation.optional_choice(status, "status", SALE_STATUSES)
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _SALE_SELECT + "WHERE (? IS NULL OR v.shop_id = ?) AND (? IS NULL OR v.status = ?) "
        "AND (? IS NULL OR date(v.opened_at) >= ?) "
        "AND (? IS NULL OR date(v.opened_at) <= ?) "
        "AND (? IS NULL OR v.code LIKE ? ESCAPE '\\' OR v.customer_name LIKE ? ESCAPE '\\') "
        "ORDER BY v.opened_at, v.code",
        list_params((shop_pk, clean_status), from_on, to_on, pattern, pattern_slots=2),
    ).fetchall()
    sales = [records.row_dict(row, _SALE_FIELDS) for row in rows]
    if not sales:
        return []
    placeholders = ", ".join("?" for _ in sales)
    line_rows = conn.execute(
        "SELECT l.*, v.code AS sale_code FROM retail_sale_lines l "
        f"JOIN retail_sales v ON v.id = l.sale_id WHERE l.sale_id IN ({placeholders}) "
        "ORDER BY l.id",
        tuple(sale["id"] for sale in sales),
    ).fetchall()
    by_sale: dict[int, list[dict[str, object]]] = {num(sale, "id"): [] for sale in sales}
    discount_by_sale = {num(sale, "id"): num(sale, "discount_pct") for sale in sales}
    for line_row in line_rows:
        by_sale[int(line_row["sale_id"])].append(
            _line_dict(line_row, discount_by_sale[int(line_row["sale_id"])])
        )
    return [_finish_sale(sale, by_sale[num(sale, "id")]) for sale in sales]


def sale_payments(conn: sqlite3.Connection, sale_pk: int) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT p.*, v.code AS sale_code FROM retail_sale_payments p "
        "JOIN retail_sales v ON v.id = p.sale_id WHERE p.sale_id = ? ORDER BY p.id",
        (sale_pk,),
    ).fetchall()
    return [records.row_dict(row, _PAYMENT_FIELDS) for row in rows]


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
    occurred = moment(at, "at")
    with store.write_transaction():
        sale = get_sale(store.conn, sale_code)
        require_open_sale(sale, "take new lines")
        product = get_product(store.conn, product_code)
        if product["shop_code"] != sale["shop_code"]:
            raise ConflictError(
                f"product {product['code']} belongs to {product['shop_code']}, "
                f"sale {sale['code']} is at {sale['shop_code']}",
                code="product_wrong_shop",
            )
        if product["status"] != "active":
            raise ConflictError(
                f"product {product['code']} is discontinued at {product['shop_code']}",
                code="product_discontinued",
            )
        move_stock(
            store,
            actor,
            product,
            kind="sale",
            delta_units=-clean_quantity,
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
                raise ConflictError(
                    f"line quantity {merged} exceeds {MAX_LINE_QUANTITY}",
                    code="line_quantity_exceeded",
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


def pay_sale(
    store: Store,
    actor: str,
    code: str,
    *,
    amount_cents: int,
    method: str = "card",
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
    paid_moment = moment(paid_at, "paid_at")
    with store.write_transaction():
        sale = get_sale(store.conn, code)
        require_open_sale(sale, "take payment")
        if num(sale, "line_count") == 0:
            raise ConflictError(f"sale {sale['code']} has no lines to pay for", code="sale_empty")
        balance = num(sale, "balance_cents")
        if amount == 0 and balance > 0:
            raise ConflictError(
                f"sale {sale['code']} still owes {balance} cents", code="payment_too_small"
            )
        if clean_method != "cash" and amount > balance:
            raise ConflictError(
                f"{clean_method} payment {amount} exceeds balance {balance} "
                f"on sale {sale['code']}; only cash makes change",
                code="payment_exceeds_balance",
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
        if num(fresh, "paid_cents") >= num(fresh, "total_cents"):
            store.conn.execute(
                "UPDATE retail_sales SET status = 'completed', completed_at = ?, "
                "updated_at = ? WHERE id = ?",
                (timeutil.format_datetime(paid_moment), timeutil.now_stamp(), sale["id"]),
            )
            store.audit(
                actor,
                "completed",
                "retail_sale",
                records.record_id(sale),
                {
                    "code": sale["code"],
                    "total_cents": fresh["total_cents"],
                    "paid_cents": fresh["paid_cents"],
                    "change_cents": num(fresh, "paid_cents") - num(fresh, "total_cents"),
                },
            )
            fresh = get_sale(store.conn, code)
    fresh["payment_cents"] = amount
    fresh["payment_method"] = clean_method
    return fresh


def void_sale(
    store: Store,
    actor: str,
    code: str,
    *,
    reason: str | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Void an open, unpaid sale and put every unit back.

    The reason is required and audited; once money has landed
    the sale must complete and any correction goes through a
    return, so the payment trail is never quietly unwound.
    """
    clean_reason = require_reason(reason, "void a sale")
    occurred = moment(at, "at")
    with store.write_transaction():
        sale = get_sale(store.conn, code)
        require_open_sale(sale, "be voided")
        if num(sale, "paid_cents") > 0:
            raise ConflictError(
                f"sale {sale['code']} has {sale['paid_cents']} cents paid and cannot void",
                code="sale_has_payments",
            )
        for line in sale_lines(store.conn, sale):
            product = get_product(store.conn, str(line["product_code"]))
            move_stock(
                store,
                actor,
                product,
                kind="void_restore",
                delta_units=num(line, "quantity"),
                reason=clean_reason,
                ref_code=str(sale["code"]),
                occurred_text=timeutil.format_datetime(occurred),
            )
        store.conn.execute(
            "UPDATE retail_sales SET status = 'voided', void_reason = ?, "
            "completed_at = ?, updated_at = ? WHERE id = ?",
            (
                clean_reason,
                timeutil.format_datetime(occurred),
                timeutil.now_stamp(),
                sale["id"],
            ),
        )
        store.audit(
            actor,
            "voided",
            "retail_sale",
            records.record_id(sale),
            {"code": sale["code"], "reason": clean_reason, "units": sale["units"]},
        )
    return get_sale(store.conn, code)
