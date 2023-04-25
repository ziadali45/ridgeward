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

from ridgeward import dining_common as dc
from ridgeward import records, validation
from ridgeward.declared_creates import creator
from ridgeward.retail_common import (
    margin_bps,
    refuse,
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
    price, cost = dc.num(product, "price_cents"), dc.num(product, "cost_cents")
    stock, point = dc.num(product, "stock_units"), dc.num(product, "reorder_point")
    product["unit_margin_cents"] = price - cost
    product["margin_bps"] = margin_bps(price - cost, price)
    product["low_stock"] = product["status"] == "active" and stock <= point
    product["shortfall_units"] = point + 1 - stock if product["low_stock"] else 0
    product["stock_value_cents"] = stock * price
    product["stock_cost_cents"] = stock * cost
    return product


get_product = dc.mapped_getter(
    _PRODUCT_SELECT + "WHERE p.code = ?", "retail product", "product_not_found", _product_dict
)


def _money(value: int, field: str, ceiling: int) -> int:
    return validation.require_int(value, field, minimum=0, maximum=ceiling)


def _product_prepare(store: Store, cleaned: dict[str, object]) -> None:
    cleaned["shop_id"] = records.record_id(get_shop(store.conn, str(cleaned["shop_code"])))


create_product = creator(
    "retail_products",
    "retail_product",
    "retail product",
    "duplicate_product_code",
    get_product,
    (
        ("code", validation.code_field("product code")),
        ("name", dc.clean_name),
        ("category", validation.choice("category", PRODUCT_CATEGORIES)),
        ("price_cents", lambda v: _money(v, "price_cents", MAX_PRICE_CENTS)),
        ("cost_cents", lambda v: _money(v, "cost_cents", MAX_COST_CENTS), 0),
        ("tax_bps", validation.bounded("tax_bps", MAX_TAX_BPS), DEFAULT_TAX_BPS),
        ("stock_units", validation.bounded("stock_units", MAX_STOCK_UNITS), 0),
        ("reorder_point", validation.bounded("reorder_point", MAX_STOCK_UNITS), 0),
        ("status", validation.choice("status", PRODUCT_STATUSES), "active"),
        ("shop_code", None),
        ("notes", dc.clean_notes, ""),
    ),
    "code shop_id name category price_cents cost_cents tax_bps stock_units "
    "reorder_point status notes",
    prepare=_product_prepare,
)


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
    clean_category = validation.optional_choice(category, "category", PRODUCT_CATEGORIES)
    clean_status = validation.optional_choice(status, "status", PRODUCT_STATUSES)
    pattern = validation.search_pattern(search)
    params = (shop_pk, shop_pk, clean_category, clean_category, clean_status, clean_status)
    rows = conn.execute(
        _PRODUCT_SELECT + "WHERE (? IS NULL OR p.shop_id = ?) "
        "AND (? IS NULL OR p.category = ?) AND (? IS NULL OR p.status = ?) "
        "AND (? = 0 OR (p.status = 'active' AND p.stock_units <= p.reorder_point)) "
        "AND (? IS NULL OR p.code LIKE ? ESCAPE '\\' OR p.name LIKE ? ESCAPE '\\') "
        "ORDER BY s.code, p.code",
        (*params, 1 if low_only else 0, pattern, pattern, pattern),
    ).fetchall()
    return [_product_dict(row) for row in rows]


def update_product(
    store: Store,
    actor: str,
    code: str,
    *,
    category: str | None = None,
    name: str | None = None,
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
    updates = validation.collect_updates(
        ("name", name, dc.clean_name),
        ("category", category, validation.choice("category", PRODUCT_CATEGORIES)),
        ("price_cents", price_cents, validation.bounded("price_cents", MAX_PRICE_CENTS)),
        ("cost_cents", cost_cents, validation.bounded("cost_cents", MAX_COST_CENTS)),
        ("tax_bps", tax_bps, validation.bounded("tax_bps", MAX_TAX_BPS)),
        ("reorder_point", reorder_point, validation.bounded("reorder_point", MAX_STOCK_UNITS)),
        ("status", status, validation.choice("status", PRODUCT_STATUSES)),
        ("notes", notes, dc.clean_notes),
    )
    with store.write_transaction():
        product = get_product(store.conn, code)
        if updates.get("status") == "discontinued" and product["status"] == "active":
            shop = get_shop(store.conn, str(product["shop_code"]))
            stocked = dc.num(shop, "stocked_products")
            if shop["status"] == "open" and stocked == 1 and dc.num(product, "stock_units") > 0:
                refuse(
                    f"product {product['code']} is the last stocked product "
                    f"of open shop {shop['code']}",
                    "shop_last_stocked_product",
                )
        dc.apply_updates(store, actor, "retail_products", "retail_product", product, updates)
    return get_product(store.conn, code)
