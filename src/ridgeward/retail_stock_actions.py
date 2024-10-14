"""Retail stock operator actions: counts and adjustments.

The signed movement primitive stays in ``retail_stock``; the
two ways an operator drives it live here -- a shelf count that
books its exact variance as gain, loss, or match, and an
adjustment whose kind and sign must agree, the loss family
always stating why.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import timeutil, validation
from ridgeward.retail_common import refuse
from ridgeward.retail_products import get_product
from ridgeward.retail_stock import move_stock
from ridgeward.store import Store
from ridgeward.vocab_retail import ADJUSTMENT_KINDS, MAX_STOCK_UNITS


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
    occurred = dc.moment(at, "at")
    with store.write_transaction():
        product = get_product(store.conn, product_code)
        variance = counted - dc.num(product, "stock_units")
        clean_reason = (
            dc.require_reason(reason, "book a stock count variance")
            if variance
            else validation.optional_text(reason, "reason", max_length=300)
        )
        kind = "count_match" if variance == 0 else "count_loss" if variance < 0 else "count_gain"
        movement = move_stock(
            store,
            actor,
            product,
            kind,
            variance,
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
        refuse("a stock adjustment of zero units moves nothing", "no_changes")
    adds = clean_kind in ("receive", "transfer_in")
    removes = clean_kind in ("damage", "shrinkage", "transfer_out")
    if (adds and delta < 0) or (removes and delta > 0):
        direction = "add" if adds else "remove"
        refuse(
            f"a {clean_kind} movement must {direction} stock, got {delta}", "movement_sign_mismatch"
        )
    clean_reason = (
        dc.require_reason(reason, f"record {clean_kind}")
        if clean_kind in ("damage", "shrinkage")
        else validation.optional_text(reason, "reason", max_length=300)
    )
    occurred = dc.moment(at, "at")
    with store.write_transaction():
        product = get_product(store.conn, product_code)
        return move_stock(
            store,
            actor,
            product,
            clean_kind,
            delta,
            reason=clean_reason,
            occurred_text=timeutil.format_datetime(occurred),
        )
