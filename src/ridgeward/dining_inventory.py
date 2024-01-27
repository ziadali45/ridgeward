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

from ridgeward import dining_common as dc
from ridgeward import records, validation
from ridgeward.dining_venues import get_venue
from ridgeward.store import Store
from ridgeward.vocab_dining import (
    INGREDIENT_UNITS,
    MAX_STOCK_UNITS,
    MAX_UNIT_COST_CENTS,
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


def _ingredient_dict(row: records.Row) -> dict[str, object]:
    ingredient = records.row_dict(row, _INGREDIENT_FIELDS)
    stock = dc.num(ingredient, "stock_units")
    par = dc.num(ingredient, "par_units")
    unit_cost = dc.num(ingredient, "cost_cents_per_unit")
    ingredient["low_stock"] = stock < par
    ingredient["shortfall_units"] = max(0, par - stock)
    ingredient["stock_value_cents"] = stock * unit_cost
    ingredient["par_value_cents"] = par * unit_cost
    ingredient["shortfall_value_cents"] = max(0, par - stock) * unit_cost
    return ingredient


get_ingredient = dc.mapped_getter(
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
    display_name = dc.clean_name(name)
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
        dc.create_coded(
            store,
            actor,
            table="dining_ingredients",
            entity="dining_ingredient",
            label="dining ingredient",
            duplicate_code="duplicate_ingredient_code",
            code=clean_code,
            columns="code venue_id name unit stock_units par_units cost_cents_per_unit notes",
            values=(
                clean_code,
                records.record_id(host_venue),
                display_name,
                clean_unit,
                stock,
                par,
                unit_cost,
                dc.clean_notes(notes),
            ),
        )
    return get_ingredient(store.conn, clean_code)


def list_ingredients(
    conn: records.Connection,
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
