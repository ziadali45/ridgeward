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

import sqlite3

from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError
from ridgeward.retail_common import moment, num, require_reason
from ridgeward.retail_products import get_product
from ridgeward.store import Store
from ridgeward.vocab_retail import ADJUSTMENT_KINDS, MAX_STOCK_UNITS

_MOVEMENT_SELECT = (
    "SELECT mv.*, p.code AS product_code, s.code AS shop_code "
    "FROM retail_stock_movements mv "
    "JOIN retail_products p ON p.id = mv.product_id "
    "JOIN retail_shops s ON s.id = p.shop_id "
)
_MOVEMENT_FIELDS_TEXT = (
    "id product_code shop_code kind delta_units stock_after cost_cents reason ref_code occurred_at"
)
_MOVEMENT_FIELDS: tuple[str, ...] = tuple(_MOVEMENT_FIELDS_TEXT.split())


def move_stock(
    store: Store,
    actor: str,
    product: dict[str, object],
    *,
    kind: str,
    delta_units: int,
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
    stock_after = num(product, "stock_units") + delta_units
    if stock_after < 0:
        raise ConflictError(
            f"product {product['code']} has {product['stock_units']} in stock, "
            f"movement needs {-delta_units}",
            code="insufficient_stock",
        )
    if stock_after > MAX_STOCK_UNITS:
        raise ConflictError(
            f"product {product['code']} stock would exceed {MAX_STOCK_UNITS} units",
            code="stock_over_capacity",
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
            priced * num(product, "cost_cents"),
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


def list_movements(conn: sqlite3.Connection, product_pk: int) -> list[dict[str, object]]:
    """One product's movement log, oldest first."""
    rows = conn.execute(
        _MOVEMENT_SELECT + "WHERE mv.product_id = ? ORDER BY mv.id", (product_pk,)
    ).fetchall()
    return [records.row_dict(row, _MOVEMENT_FIELDS) for row in rows]


def count_stock(
    store: Store,
    actor: str,
    *,
    product_code: str,
    counted_units: int,
    reason: str | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Count the shelf and book the exact variance.

    A count that matches the book is recorded as a zero-delta
    ``count_gain``-family check (kind ``count_match``); a
    shortfall is ``count_loss`` shrinkage and a surplus is
    ``count_gain``, each priced at unit cost. Any variance
    requires a reason, because unexplained stock is how
    shrinkage hides.
    """
    counted = validation.require_int(
        counted_units, "counted_units", minimum=0, maximum=MAX_STOCK_UNITS
    )
    occurred = moment(at, "at")
    with store.write_transaction():
        product = get_product(store.conn, product_code)
        variance = counted - num(product, "stock_units")
        clean_reason = (
            require_reason(reason, "book a stock count variance")
            if variance
            else validation.optional_text(reason, "reason", max_length=300)
        )
        kind = "count_match" if variance == 0 else "count_loss" if variance < 0 else "count_gain"
        movement = move_stock(
            store,
            actor,
            product,
            kind=kind,
            delta_units=variance,
            reason=clean_reason,
            occurred_text=timeutil.format_datetime(occurred),
        )
    movement["counted_units"] = counted
    movement["variance_units"] = variance
    movement["shrinkage_units"] = max(0, -variance)
    movement["shrinkage_cents"] = movement["cost_cents"] if variance < 0 else 0
    return movement


def adjust_stock(
    store: Store,
    actor: str,
    *,
    product_code: str,
    delta_units: int,
    kind: str = "receive",
    reason: str | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Receive, damage, shrink, correct, or transfer stock.

    The kind and the sign must agree -- a receive adds, damage
    removes, a correction may go either way but never by zero --
    and the loss family always states why, so the movement log
    reads as what actually happened to the shelf.
    """
    clean_kind = validation.require_choice(kind, "kind", ADJUSTMENT_KINDS)
    delta = validation.require_int(
        delta_units, "delta_units", minimum=-MAX_STOCK_UNITS, maximum=MAX_STOCK_UNITS
    )
    if delta == 0:
        raise ConflictError("a stock adjustment of zero units moves nothing", code="no_changes")
    adds = clean_kind in ("receive", "transfer_in")
    removes = clean_kind in ("damage", "shrinkage", "transfer_out")
    if (adds and delta < 0) or (removes and delta > 0):
        direction = "add" if adds else "remove"
        raise ConflictError(
            f"a {clean_kind} movement must {direction} stock, got {delta}",
            code="movement_sign_mismatch",
        )
    clean_reason = (
        require_reason(reason, f"record {clean_kind}")
        if clean_kind in ("damage", "shrinkage")
        else validation.optional_text(reason, "reason", max_length=300)
    )
    occurred = moment(at, "at")
    with store.write_transaction():
        product = get_product(store.conn, product_code)
        return move_stock(
            store,
            actor,
            product,
            kind=clean_kind,
            delta_units=delta,
            reason=clean_reason,
            occurred_text=timeutil.format_datetime(occurred),
        )
