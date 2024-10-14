"""Retail stock movements, counts, and adjustments.

Every unit that enters or leaves a shelf leaves a movement row:
the signed delta, the stock after, and the exact-cent cost of
what moved at the product's unit cost. Stock never goes
negative -- a movement the shelf cannot cover is refused before
anything is written -- and never past the register ceiling. A
count states what is actually there; the variance against the
book stock is exact, a shortfall is shrinkage priced to the
cent, and any variance at all states why.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil
from ridgeward.retail_common import refuse
from ridgeward.retail_products import get_product
from ridgeward.store import Store
from ridgeward.vocab_retail import MAX_STOCK_UNITS

_MOVEMENT_SELECT = (
    "SELECT mv.*, p.code AS product_code, s.code AS shop_code "
    "FROM retail_stock_movements mv "
    "JOIN retail_products p ON p.id = mv.product_id "
    "JOIN retail_shops s ON s.id = p.shop_id "
)
_MOVEMENT_FIELDS: tuple[str, ...] = records.field_tuple(
    "id product_code shop_code kind delta_units stock_after cost_cents reason ref_code occurred_at"
)


def move_stock(
    store: Store,
    actor: str,
    product: dict[str, object],
    kind: str,
    delta_units: int,
    *,
    reason: str = "",
    ref_code: str = "",
    occurred_text: str,
    cost_units: int | None = None,
) -> dict[str, object]:
    """Apply one signed movement in the caller's transaction.

    The stock update and its movement row land together or not
    at all. ``cost_units`` prices movements whose delta is zero
    but whose loss is real, such as a damaged return that never
    reaches the shelf.
    """
    stock_after = dc.num(product, "stock_units") + delta_units
    if stock_after < 0:
        refuse(
            f"product {product['code']} has {product['stock_units']} in stock,"
            f"movement needs {-delta_units}",
            "insufficient_stock",
        )
    if stock_after > MAX_STOCK_UNITS:
        refuse(
            f"product {product['code']} stock would exceed {MAX_STOCK_UNITS} units",
            "stock_over_capacity",
        )
    priced = abs(delta_units) if cost_units is None else cost_units
    store.conn.execute(
        "UPDATE retail_products SET stock_units = ?, updated_at = ? WHERE id = ?",
        (stock_after, timeutil.now_stamp(), product["id"]),
    )
    movement_pk = store.insert_audited(
        actor,
        kind,
        "retail_stock_movement",
        "INSERT INTO retail_stock_movements(product_id, kind, delta_units, "
        "stock_after, cost_cents, reason, ref_code, occurred_at, created_at, "
        "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            product["id"],
            kind,
            delta_units,
            stock_after,
            priced * dc.num(product, "cost_cents"),
            reason,
            ref_code,
            occurred_text,
            timeutil.now_stamp(),
            timeutil.now_stamp(),
        ),
        {"product": product["code"], "kind": kind, "delta_units": delta_units},
    )
    row = store.conn.execute(_MOVEMENT_SELECT + "WHERE mv.id = ?", (movement_pk,)).fetchone()
    movement = records.row_dict(row, _MOVEMENT_FIELDS)
    fresh = get_product(store.conn, str(product["code"]))
    movement["stock_units"] = fresh["stock_units"]
    movement["reorder_point"] = fresh["reorder_point"]
    movement["low_stock"] = fresh["low_stock"]
    movement["shortfall_units"] = fresh["shortfall_units"]
    return movement
