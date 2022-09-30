"""Retail shops: the register every product and sale hangs off.

A shop sits in a zone with a kind and a status. Its status is
earned in one direction: ``open`` requires at least one active
product with stock on the shelf, so a shop is registered closed
or seasonal, stocked, and only then opened -- and discontinuing
or selling out the last stocked product of an open shop is
refused rather than leaving an open sign on empty shelves.
``seasonal`` and ``closed`` shops take no sales, and a shop with
sales still open at the till cannot close over them.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, validation, zones
from ridgeward.errors import ConflictError
from ridgeward.retail_common import apply_updates, clean_name, clean_notes, create_coded, num
from ridgeward.store import Store
from ridgeward.vocab_retail import SHOP_KINDS, SHOP_STATUSES

_SHOP_SELECT = (
    "SELECT s.*, z.code AS zone_code, "
    "(SELECT COUNT(*) FROM retail_products p WHERE p.shop_id = s.id) AS products_count, "
    "(SELECT COUNT(*) FROM retail_products p WHERE p.shop_id = s.id "
    "AND p.status = 'active') AS active_products, "
    "(SELECT COUNT(*) FROM retail_products p WHERE p.shop_id = s.id "
    "AND p.status = 'active' AND p.stock_units > 0) AS stocked_products, "
    "(SELECT COALESCE(SUM(p.stock_units), 0) FROM retail_products p "
    "WHERE p.shop_id = s.id) AS stock_units_total, "
    "(SELECT COALESCE(SUM(p.stock_units * p.cost_cents), 0) FROM retail_products p "
    "WHERE p.shop_id = s.id) AS stock_cost_cents, "
    "(SELECT COUNT(*) FROM retail_products p WHERE p.shop_id = s.id "
    "AND p.status = 'active' AND p.stock_units <= p.reorder_point) AS low_stock_products, "
    "(SELECT COUNT(*) FROM retail_sales v WHERE v.shop_id = s.id "
    "AND v.status = 'open') AS open_sales, "
    "(SELECT COUNT(*) FROM retail_purchase_orders o WHERE o.shop_id = s.id "
    "AND o.status != 'received') AS open_orders "
    "FROM retail_shops s JOIN zones z ON z.id = s.zone_id "
)
_SHOP_FIELDS_TEXT = (
    "id code name kind zone_code status products_count active_products "
    "stocked_products stock_units_total stock_cost_cents low_stock_products "
    "open_sales open_orders notes"
)
_SHOP_FIELDS: tuple[str, ...] = tuple(_SHOP_FIELDS_TEXT.split())

get_shop = records.code_getter(
    _SHOP_SELECT + "WHERE s.code = ?", _SHOP_FIELDS, "retail shop", "shop_not_found"
)


def require_openable(shop: dict[str, object]) -> None:
    """Opening is earned: something stocked must actually be sellable."""
    if num(shop, "stocked_products") == 0:
        raise ConflictError(
            f"shop {shop['code']} cannot open with no stocked active product",
            code="shop_no_stocked_products",
        )


def create_shop(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    zone_code: str,
    status: str = "closed",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "shop code")
    clean_status = validation.require_choice(status, "status", SHOP_STATUSES)
    if clean_status == "open":
        # A brand-new shop has no shelf yet, so the earned-open
        # rule refuses here exactly as it would on a later update.
        raise ConflictError(
            f"shop {clean_code} cannot open with no stocked active product",
            code="shop_no_stocked_products",
        )
    with store.write_transaction():
        create_coded(
            store,
            actor,
            table="retail_shops",
            entity="retail_shop",
            label="retail shop",
            duplicate_code="duplicate_shop_code",
            code=clean_code,
            sql=(
                "INSERT INTO retail_shops(code, name, kind, zone_id, status, "
                "notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
            ),
            values=(
                clean_code,
                clean_name(name),
                validation.require_choice(kind, "kind", SHOP_KINDS),
                zones.zone_id(store.conn, zone_code),
                clean_status,
                clean_notes(notes),
            ),
        )
    return get_shop(store.conn, clean_code)


def list_shops(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    kind: str | None = None,
    zone_code: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    return records.filtered_rows(
        conn,
        _SHOP_SELECT,
        _SHOP_FIELDS,
        (
            ("s.status", validation.optional_choice(status, "status", SHOP_STATUSES)),
            ("s.kind", validation.optional_choice(kind, "kind", SHOP_KINDS)),
            ("s.zone_id", zone_pk),
        ),
        search_pattern=validation.search_pattern(search),
        search_columns=("s.code", "s.name"),
        order_by="s.code",
    )


def update_shop(
    store: Store,
    actor: str,
    code: str,
    *,
    name: str | None = None,
    kind: str | None = None,
    status: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Correct a shop or move its status, honouring the earned rules.

    Opening re-checks the stocked shelf, and leaving ``open``
    while sales sit unfinished at the till is refused: those
    customers are mid-transaction, not a rounding error.
    """
    updates: dict[str, object] = {}
    if name is not None:
        updates["name"] = clean_name(name)
    if kind is not None:
        updates["kind"] = validation.require_choice(kind, "kind", SHOP_KINDS)
    if status is not None:
        updates["status"] = validation.require_choice(status, "status", SHOP_STATUSES)
    if notes is not None:
        updates["notes"] = clean_notes(notes)
    with store.write_transaction():
        shop = get_shop(store.conn, code)
        target = updates.get("status")
        if target == "open" and shop["status"] != "open":
            require_openable(shop)
        leaving_open = shop["status"] == "open" and target not in (None, "open")
        if leaving_open and num(shop, "open_sales"):
            raise ConflictError(
                f"shop {shop['code']} has {shop['open_sales']} open sale(s) at the till",
                code="shop_has_open_sales",
            )
        apply_updates(
            store,
            actor,
            table="retail_shops",
            entity="retail_shop",
            record=shop,
            updates=updates,
        )
    return get_shop(store.conn, code)
