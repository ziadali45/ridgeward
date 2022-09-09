"""Dining ingredient inventory, stock movements, and waste.

An ingredient belongs to a venue and is counted in exact integer
units of its kind -- grams of flour, millilitres of milk, pieces of
bread -- never floats, so a stock count reconciles to the unit.
Each carries a par level: below par is low stock, reported with the
exact shortfall. Every change is a movement row (receive, use,
count correction, transfer, and the waste family: waste, spoilage,
breakage, expired) recording the signed delta, the stock after,
and the exact-cent cost of what moved at the ingredient's unit
cost. Waste always states why and can never take stock below zero:
you cannot spoil what you do not have.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation
from ridgeward.dining_common import (
    clean_name,
    clean_notes,
    create_coded,
    mapped_getter,
    moment,
    num,
    require_reason,
)
from ridgeward.dining_venues import get_venue
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.vocab_dining import (
    ADJUSTMENT_MOVEMENT_KINDS,
    INGREDIENT_UNITS,
    MAX_STOCK_UNITS,
    MAX_UNIT_COST_CENTS,
    WASTE_KINDS,
)

_INGREDIENT_SELECT = (
    "SELECT g.*, v.code AS venue_code, "
    "(SELECT COUNT(*) FROM dining_stock_movements mv "
    "WHERE mv.ingredient_id = g.id) AS movements_count, "
    "(SELECT COALESCE(SUM(-mv.delta_units), 0) FROM dining_stock_movements mv "
    "WHERE mv.ingredient_id = g.id AND mv.kind IN "
    "('waste', 'spoilage', 'breakage', 'expired')) AS wasted_units_total, "
    "(SELECT COALESCE(SUM(mv.cost_cents), 0) FROM dining_stock_movements mv "
    "WHERE mv.ingredient_id = g.id AND mv.kind IN "
    "('waste', 'spoilage', 'breakage', 'expired')) AS wasted_cents_total "
    "FROM dining_ingredients g JOIN dining_venues v ON v.id = g.venue_id "
)
_INGREDIENT_FIELDS_TEXT = (
    "id code venue_code name unit stock_units par_units "
    "cost_cents_per_unit movements_count wasted_units_total "
    "wasted_cents_total notes"
)
_INGREDIENT_FIELDS: tuple[str, ...] = tuple(_INGREDIENT_FIELDS_TEXT.split())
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


def _ingredient_dict(row: sqlite3.Row) -> dict[str, object]:
    ingredient = records.row_dict(row, _INGREDIENT_FIELDS)
    stock = num(ingredient, "stock_units")
    par = num(ingredient, "par_units")
    unit_cost = num(ingredient, "cost_cents_per_unit")
    ingredient["low_stock"] = stock < par
    ingredient["shortfall_units"] = max(0, par - stock)
    ingredient["stock_value_cents"] = stock * unit_cost
    ingredient["par_value_cents"] = par * unit_cost
    ingredient["shortfall_value_cents"] = max(0, par - stock) * unit_cost
    return ingredient


get_ingredient = mapped_getter(
    _INGREDIENT_SELECT + "WHERE g.code = ?",
    "dining ingredient",
    "ingredient_not_found",
    _ingredient_dict,
)


def create_ingredient(
    store: Store,
    actor: str,
    *,
    code: str,
    venue_code: str,
    unit: str,
    name: str,
    stock_units: int = 0,
    par_units: int = 0,
    cost_cents_per_unit: int = 0,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "ingredient code")
    display_name = clean_name(name)
    clean_unit = validation.require_choice(unit, "unit", INGREDIENT_UNITS)
    stock = validation.require_int(stock_units, "stock_units", minimum=0, maximum=MAX_STOCK_UNITS)
    par = validation.require_int(par_units, "par_units", minimum=0, maximum=MAX_STOCK_UNITS)
    unit_cost = validation.require_int(
        cost_cents_per_unit,
        "cost_cents_per_unit",
        minimum=0,
        maximum=MAX_UNIT_COST_CENTS,
    )
    with store.write_transaction():
        host_venue = get_venue(store.conn, venue_code)
        create_coded(
            store,
            actor,
            table="dining_ingredients",
            entity="dining_ingredient",
            label="dining ingredient",
            duplicate_code="duplicate_ingredient_code",
            code=clean_code,
            sql=(
                "INSERT INTO dining_ingredients(code, venue_id, name, unit, stock_units, "
                "par_units, cost_cents_per_unit, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            ),
            values=(
                clean_code,
                records.record_id(host_venue),
                display_name,
                clean_unit,
                stock,
                par,
                unit_cost,
                clean_notes(notes),
            ),
        )
    return get_ingredient(store.conn, clean_code)


def list_ingredients(
    conn: sqlite3.Connection,
    *,
    venue_code: str | None = None,
    unit: str | None = None,
    low_only: bool = False,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_unit = validation.optional_choice(unit, "unit", INGREDIENT_UNITS)
    venue_pk = records.record_id(get_venue(conn, venue_code)) if venue_code else None
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _INGREDIENT_SELECT + "WHERE (? IS NULL OR g.venue_id = ?) AND (? IS NULL OR g.unit = ?) "
        "AND (? = 0 OR g.stock_units < g.par_units) "
        "AND (? IS NULL OR g.code LIKE ? ESCAPE '\\' OR g.name LIKE ? ESCAPE '\\') "
        "ORDER BY v.code, g.code",
        (
            venue_pk,
            venue_pk,
            clean_unit,
            clean_unit,
            1 if low_only else 0,
            pattern,
            pattern,
            pattern,
        ),
    ).fetchall()
    return [_ingredient_dict(row) for row in rows]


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
    stock_after = num(ingredient, "stock_units") + delta_units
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
    cost_cents = abs(delta_units) * num(ingredient, "cost_cents_per_unit")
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
    occurred = moment(at, "at")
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
    clean_reason = require_reason(reason, f"record {clean_kind}")
    return _apply_movement(
        store,
        actor,
        ingredient_code,
        kind=clean_kind,
        delta_units=-clean_units,
        reason=clean_reason,
        at=at,
    )
