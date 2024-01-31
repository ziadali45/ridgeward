"""Dining stock movements: adjustments and waste.

Every stock change is a movement row -- receive, use, count
correction, transfer, and the waste family -- recording the signed
delta, the stock after, and the exact-cent cost of what moved at
the ingredient's unit cost. Waste always states why and can never
take stock below zero. The ingredient register stays in
``dining_inventory``.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.dining_inventory import get_ingredient
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.vocab_dining import (
    ADJUSTMENT_MOVEMENT_KINDS,
    MAX_STOCK_UNITS,
    WASTE_KINDS,
)

_MOVEMENT_FIELDS_TEXT = (
    "id ingredient_code venue_code kind delta_units stock_after cost_cents reason occurred_at"
)
_MOVEMENT_FIELDS: tuple[str, ...] = tuple(_MOVEMENT_FIELDS_TEXT.split())
_MOVEMENT_SELECT = (
    "SELECT mv.*, g.code AS ingredient_code, v.code AS venue_code "
    "FROM dining_stock_movements mv "
    "JOIN dining_ingredients g ON g.id = mv.ingredient_id "
    "JOIN dining_venues v ON v.id = g.venue_id "
)


def _move_stock(
    store: Store,
    actor: str,
    ingredient: dict[str, object],
    *,
    kind: str,
    delta_units: int,
    reason: str,
    occurred_text: str,
) -> dict[str, object]:
    """Apply one signed movement in the caller's transaction.

    The stock update and its movement row land together or not at
    all, and a movement that would take stock below zero is
    refused before either is written.
    """
    stock_after = dc.num(ingredient, "stock_units") + delta_units
    if stock_after < 0:
        raise ConflictError(
            f"ingredient {ingredient['code']} has {ingredient['stock_units']} "
            f"{ingredient['unit']} in stock, movement needs {-delta_units}",
            code="insufficient_stock",
        )
    if stock_after > MAX_STOCK_UNITS:
        raise ConflictError(
            f"ingredient {ingredient['code']} stock would exceed {MAX_STOCK_UNITS} units",
            code="stock_over_capacity",
        )
    cost_cents = abs(delta_units) * dc.num(ingredient, "cost_cents_per_unit")
    store.conn.execute(
        "UPDATE dining_ingredients SET stock_units = ?, updated_at = ? WHERE id = ?",
        (stock_after, timeutil.now_stamp(), ingredient["id"]),
    )
    movement_pk = store.insert_audited(
        actor,
        kind,
        "dining_stock_movement",
        "INSERT INTO dining_stock_movements(ingredient_id, kind, delta_units, "
        "stock_after, cost_cents, reason, occurred_at, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            ingredient["id"],
            kind,
            delta_units,
            stock_after,
            cost_cents,
            reason,
            occurred_text,
            timeutil.now_stamp(),
            timeutil.now_stamp(),
        ),
        {
            "ingredient": ingredient["code"],
            "kind": kind,
            "delta_units": delta_units,
            "stock_after": stock_after,
        },
    )
    row = store.conn.execute(_MOVEMENT_SELECT + "WHERE mv.id = ?", (movement_pk,)).fetchone()
    movement = records.row_dict(row, _MOVEMENT_FIELDS)
    fresh = get_ingredient(store.conn, str(ingredient["code"]))
    movement["stock_units"] = fresh["stock_units"]
    movement["par_units"] = fresh["par_units"]
    movement["low_stock"] = fresh["low_stock"]
    movement["shortfall_units"] = fresh["shortfall_units"]
    return movement


def _apply_movement(
    store: Store,
    actor: str,
    ingredient_code: str,
    *,
    kind: str,
    delta_units: int,
    reason: str,
    at: str | None,
) -> dict[str, object]:
    """One movement against a named ingredient, in one transaction.

    Adjustments and waste differ only in how their kind, sign, and
    reason are validated; the fetch-move-record tail is the same,
    so it lives here once.
    """
    occurred = dc.moment(at, "at")
    with store.write_transaction():
        ingredient = get_ingredient(store.conn, ingredient_code)
        return _move_stock(
            store,
            actor,
            ingredient,
            kind=kind,
            delta_units=delta_units,
            reason=reason,
            occurred_text=timeutil.format_datetime(occurred),
        )


def adjust_stock(
    store: Store,
    actor: str,
    *,
    ingredient_code: str,
    delta_units: int,
    kind: str = "receive",
    reason: str | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Receive, use, recount, or transfer stock by a signed delta.

    The kind and the sign must agree -- a receive adds, a use
    removes, a count correction may go either way but never by
    zero -- so the movement log reads as what actually happened.
    """
    clean_kind = validation.require_choice(kind, "kind", ADJUSTMENT_MOVEMENT_KINDS)
    delta = validation.require_int(
        delta_units,
        "delta_units",
        minimum=-MAX_STOCK_UNITS,
        maximum=MAX_STOCK_UNITS,
    )
    if delta == 0:
        raise ConflictError("a stock adjustment of zero units moves nothing", code="no_changes")
    if clean_kind in ("receive", "transfer_in") and delta < 0:
        raise ConflictError(
            f"a {clean_kind} movement must add stock, got {delta}",
            code="movement_sign_mismatch",
        )
    if clean_kind in ("use", "transfer_out") and delta > 0:
        raise ConflictError(
            f"a {clean_kind} movement must remove stock, got {delta}",
            code="movement_sign_mismatch",
        )
    clean_reason = validation.optional_text(reason, "reason", max_length=300)
    return _apply_movement(
        store,
        actor,
        ingredient_code,
        kind=clean_kind,
        delta_units=delta,
        reason=clean_reason,
        at=at,
    )


def record_waste(
    store: Store,
    actor: str,
    *,
    ingredient_code: str,
    units: int,
    kind: str = "waste",
    reason: str | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Log waste, spoilage, breakage, or expiry against stock.

    The reason is required and the exact-cent cost is the units
    times the ingredient's unit cost, so the waste report argues
    from figures, not impressions.
    """
    clean_kind = validation.require_choice(kind, "kind", WASTE_KINDS)
    clean_units = validation.require_int(units, "units", minimum=1, maximum=MAX_STOCK_UNITS)
    clean_reason = dc.require_reason(reason, f"record {clean_kind}")
    return _apply_movement(
        store,
        actor,
        ingredient_code,
        kind=clean_kind,
        delta_units=-clean_units,
        reason=clean_reason,
        at=at,
    )
