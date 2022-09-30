"""Retail products: SKUs on a shop's shelf, priced to the cent.

Each product carries an exact-cent shelf price and unit cost, its
own tax rate in basis points, exact stock units, and a reorder
point: at or below the point is low stock, reported with the
exact shortfall back above it. Stock itself is never edited
here -- it moves only through sales, returns, counts,
adjustments, and purchase-order receipts, each leaving a
movement row -- so the shelf count always reconciles to the log.
Repricing never rewrites sale lines already rung up, because
lines snapshot what was charged.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, validation
from ridgeward.errors import ConflictError
from ridgeward.retail_common import (
    apply_updates,
    clean_name,
    clean_notes,
    create_coded,
    mapped_getter,
    margin_bps,
    num,
)
from ridgeward.retail_shops import get_shop
from ridgeward.store import Store
from ridgeward.vocab_retail import (
    DEFAULT_TAX_BPS,
    MAX_COST_CENTS,
    MAX_PRICE_CENTS,
    MAX_STOCK_UNITS,
    MAX_TAX_BPS,
    PRODUCT_CATEGORIES,
    PRODUCT_STATUSES,
)

_PRODUCT_SELECT = (
    "SELECT p.*, s.code AS shop_code, "
    "(SELECT COALESCE(SUM(l.quantity), 0) FROM retail_sale_lines l "
    "JOIN retail_sales v ON v.id = l.sale_id "
    "WHERE l.product_id = p.id AND v.status = 'completed') AS units_sold, "
    "(SELECT COALESCE(SUM(r.quantity), 0) FROM retail_returns r "
    "WHERE r.product_id = p.id) AS units_returned, "
    "(SELECT COUNT(*) FROM retail_stock_movements mv "
    "WHERE mv.product_id = p.id) AS movements_count "
    "FROM retail_products p JOIN retail_shops s ON s.id = p.shop_id "
)
_PRODUCT_FIELDS_TEXT = (
    "id code shop_code name category price_cents cost_cents tax_bps "
    "stock_units reorder_point status units_sold units_returned movements_count notes"
)
_PRODUCT_FIELDS: tuple[str, ...] = tuple(_PRODUCT_FIELDS_TEXT.split())


def _product_dict(row: sqlite3.Row) -> dict[str, object]:
    product = records.row_dict(row, _PRODUCT_FIELDS)
    price, cost = num(product, "price_cents"), num(product, "cost_cents")
    stock, point = num(product, "stock_units"), num(product, "reorder_point")
    product["unit_margin_cents"] = price - cost
    product["margin_bps"] = margin_bps(price - cost, price)
    product["low_stock"] = product["status"] == "active" and stock <= point
    product["shortfall_units"] = point + 1 - stock if product["low_stock"] else 0
    product["stock_value_cents"] = stock * price
    product["stock_cost_cents"] = stock * cost
    return product


get_product = mapped_getter(
    _PRODUCT_SELECT + "WHERE p.code = ?", "retail product", "product_not_found", _product_dict
)


def _money(value: int, field: str, ceiling: int) -> int:
    return validation.require_int(value, field, minimum=0, maximum=ceiling)


def create_product(
    store: Store,
    actor: str,
    *,
    code: str,
    shop_code: str,
    name: str,
    category: str,
    price_cents: int,
    cost_cents: int = 0,
    tax_bps: int = DEFAULT_TAX_BPS,
    stock_units: int = 0,
    reorder_point: int = 0,
    status: str = "active",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "product code")
    values = (
        clean_code,
        clean_name(name),
        validation.require_choice(category, "category", PRODUCT_CATEGORIES),
        _money(price_cents, "price_cents", MAX_PRICE_CENTS),
        _money(cost_cents, "cost_cents", MAX_COST_CENTS),
        validation.require_int(tax_bps, "tax_bps", minimum=0, maximum=MAX_TAX_BPS),
        validation.require_int(stock_units, "stock_units", minimum=0, maximum=MAX_STOCK_UNITS),
        validation.require_int(reorder_point, "reorder_point", minimum=0, maximum=MAX_STOCK_UNITS),
        validation.require_choice(status, "status", PRODUCT_STATUSES),
        clean_notes(notes),
    )
    with store.write_transaction():
        shop = get_shop(store.conn, shop_code)
        create_coded(
            store,
            actor,
            table="retail_products",
            entity="retail_product",
            label="retail product",
            duplicate_code="duplicate_product_code",
            code=clean_code,
            sql=(
                "INSERT INTO retail_products(code, shop_id, name, category, price_cents, "
                "cost_cents, tax_bps, stock_units, reorder_point, status, notes, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            ),
            values=(values[0], records.record_id(shop), *values[1:]),
        )
    return get_product(store.conn, clean_code)


def list_products(
    conn: sqlite3.Connection,
    *,
    shop_code: str | None = None,
    category: str | None = None,
    status: str | None = None,
    low_only: bool = False,
    search: str | None = None,
) -> list[dict[str, object]]:
    shop_pk = records.record_id(get_shop(conn, shop_code)) if shop_code else None
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _PRODUCT_SELECT + "WHERE (? IS NULL OR p.shop_id = ?) "
        "AND (? IS NULL OR p.category = ?) AND (? IS NULL OR p.status = ?) "
        "AND (? = 0 OR (p.status = 'active' AND p.stock_units <= p.reorder_point)) "
        "AND (? IS NULL OR p.code LIKE ? ESCAPE '\\' OR p.name LIKE ? ESCAPE '\\') "
        "ORDER BY s.code, p.code",
        (
            shop_pk,
            shop_pk,
            validation.optional_choice(category, "category", PRODUCT_CATEGORIES),
            validation.optional_choice(category, "category", PRODUCT_CATEGORIES),
            validation.optional_choice(status, "status", PRODUCT_STATUSES),
            validation.optional_choice(status, "status", PRODUCT_STATUSES),
            1 if low_only else 0,
            pattern,
            pattern,
            pattern,
        ),
    ).fetchall()
    return [_product_dict(row) for row in rows]


def update_product(
    store: Store,
    actor: str,
    code: str,
    *,
    name: str | None = None,
    category: str | None = None,
    price_cents: int | None = None,
    cost_cents: int | None = None,
    tax_bps: int | None = None,
    reorder_point: int | None = None,
    status: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Reprice, recategorise, or discontinue a product.

    Discontinuing the last stocked active product of an open shop
    is refused: the open sign would be lying. Stock is absent on
    purpose -- counts and adjustments own it, with a movement row.
    """
    updates: dict[str, object] = {}
    if name is not None:
        updates["name"] = clean_name(name)
    if category is not None:
        updates["category"] = validation.require_choice(category, "category", PRODUCT_CATEGORIES)
    if price_cents is not None:
        updates["price_cents"] = _money(price_cents, "price_cents", MAX_PRICE_CENTS)
    if cost_cents is not None:
        updates["cost_cents"] = _money(cost_cents, "cost_cents", MAX_COST_CENTS)
    if tax_bps is not None:
        updates["tax_bps"] = validation.require_int(
            tax_bps, "tax_bps", minimum=0, maximum=MAX_TAX_BPS
        )
    if reorder_point is not None:
        updates["reorder_point"] = validation.require_int(
            reorder_point, "reorder_point", minimum=0, maximum=MAX_STOCK_UNITS
        )
    if status is not None:
        updates["status"] = validation.require_choice(status, "status", PRODUCT_STATUSES)
    if notes is not None:
        updates["notes"] = clean_notes(notes)
    with store.write_transaction():
        product = get_product(store.conn, code)
        if updates.get("status") == "discontinued" and product["status"] == "active":
            shop = get_shop(store.conn, str(product["shop_code"]))
            stocked = num(shop, "stocked_products")
            if shop["status"] == "open" and stocked == 1 and num(product, "stock_units") > 0:
                raise ConflictError(
                    f"product {product['code']} is the last stocked product "
                    f"of open shop {shop['code']}",
                    code="shop_last_stocked_product",
                )
        apply_updates(
            store,
            actor,
            table="retail_products",
            entity="retail_product",
            record=product,
            updates=updates,
        )
    return get_product(store.conn, code)
