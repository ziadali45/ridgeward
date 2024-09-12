"""Dining stock waste: recording and reporting spoilage.

Waste always states why and can never take stock below zero;
the exact-cent cost is the units times the ingredient's unit
cost, so the waste report argues from figures, not
impressions. The report answers negative when any waste
lands in its window.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import dining_stock, dining_venues, records, validation
from ridgeward.store import Store
from ridgeward.vocab_dining import MAX_STOCK_UNITS, WASTE_KINDS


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
    return dining_stock.apply_movement(
        store,
        actor,
        ingredient_code,
        kind=clean_kind,
        delta_units=-clean_units,
        reason=clean_reason,
        at=at,
    )


def waste_report(
    conn: records.Connection, *, venue_code: str | None = None, from_on: str | None = None,
    to_on: str | None = None
) -> dict[str, object]:
    """Waste, spoilage, breakage, and expiry by venue and kind."""
    venue_pk = records.record_id(dining_venues.get_venue(conn, venue_code)) if venue_code else None
    start, end = dc.window_bounds(from_on, to_on)
    rows = conn.execute(
        "SELECT v.code AS venue_code, mv.kind AS kind, COUNT(*) AS events, "
        "SUM(-mv.delta_units) AS units, SUM(mv.cost_cents) AS cost_cents "
        "FROM dining_stock_movements mv "
        "JOIN dining_ingredients g ON g.id = mv.ingredient_id "
        "JOIN dining_venues v ON v.id = g.venue_id "
        "WHERE mv.kind IN ('waste', 'spoilage', 'breakage', 'expired') "
        "AND (? IS NULL OR g.venue_id = ?) "
        "AND (? IS NULL OR date(mv.occurred_at) >= ?) "
        "AND (? IS NULL OR date(mv.occurred_at) <= ?) "
        "GROUP BY v.code, mv.kind ORDER BY v.code, mv.kind",
        (venue_pk, venue_pk, start, start, end, end),
    ).fetchall()
    report_rows = [
        {
            "venue_code": str(row["venue_code"]),
            "kind": str(row["kind"]),
            "events": int(row["events"]),
            "units": int(row["units"]),
            "cost_cents": int(row["cost_cents"]),
        }
        for row in rows
    ]
    by_kind = dict.fromkeys(WASTE_KINDS, 0)
    for report_row in report_rows:
        by_kind[str(report_row["kind"])] += dc.num(report_row, "cost_cents")
    return {
        "venue_code": venue_code.upper() if venue_code else None,
        "from_on": start,
        "to_on": end,
        "rows": report_rows,
        "events_total": sum(dc.num(row, "events") for row in report_rows),
        "units_total": sum(dc.num(row, "units") for row in report_rows),
        "waste_cents_total": sum(dc.num(row, "cost_cents") for row in report_rows),
        "waste_cents_by_kind": by_kind,
    }
