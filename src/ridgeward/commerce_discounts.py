"""Commerce discount leakage report by trading area.

Split from commerce_revenue, which keeps the reconciliation.
Each area states its undiscounted base fields and its give-
away field (dining comps are its discount; areas with no
discount concept state a zero base), and leakage is the
give-away measured against that base over the window.
"""

from __future__ import annotations

import sqlite3

from ridgeward import commerce_common as cc
from ridgeward import validation
from ridgeward.commerce_revenue import _SPECS

# Discount bases per area: which revenue totals fields form
# the undiscounted base, and which field is the give-away.
# Dining comps are its discount; areas with no discount
# concept state a zero base rather than a borrowed one.
_DISCOUNT_FIELDS: dict[str, tuple[tuple[str, ...], str | None]] = {
    "ticketing": (("list_price_cents",), "discount_cents"),
    "retail": (("gross_cents",), "discount_cents"),
    "dining": (("subtotal_cents",), "comp_cents"),
    "lodge": ((), None),
    "banquet": ((), None),
    "spa": (("gross_cents",), "discount_cents"),
    "school": ((), None),
    "tours": (("gross_cents",), "discount_cents"),
    "parking": ((), None),
    "events": ((), None),
    "kids": (("gross_cents",), "discount_cents"),
}


def discount_leakage(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
    threshold_bps: int = 2000,
) -> dict[str, object]:
    """Discounts and comps as basis points of the undiscounted base.

    The base is each area's own pre-discount figure (list
    price, shelf gross, tab subtotal) over the same window
    the reconciliation uses. An area leaking more than the
    threshold -- twenty percent by default -- is counted in
    ``attention`` so a quiet discount creep exits 1.
    """
    threshold = validation.require_int(threshold_bps, "threshold_bps", minimum=0, maximum=10_000)
    start, end = cc.window(from_on, to_on)
    rows: list[dict[str, object]] = []
    for spec in _SPECS:
        area = spec[0]
        base_fields, discount_field = _DISCOUNT_FIELDS[area]
        totals = cc.totals_of(spec[2](conn, start, end))
        base = sum(cc.num(totals, field) for field in base_fields)
        given = cc.num(totals, discount_field) if discount_field else 0
        rows.append(
            {
                "area": area,
                "basis": spec[1] if discount_field else "none",
                "base_cents": base,
                "discount_cents": given,
                "kept_cents": base - given,
                "discount_bps": cc.bps(given, base),
                "over_threshold": cc.bps(given, base) > threshold,
            }
        )
    rows.insert(
        7,
        {
            "area": "rentals",
            "basis": "none",
            "base_cents": 0,
            "discount_cents": 0,
            "kept_cents": 0,
            "discount_bps": 0,
            "over_threshold": False,
        },
    )
    base_total = sum(cc.num(row, "base_cents") for row in rows)
    given_total = sum(cc.num(row, "discount_cents") for row in rows)
    return {
        "from_on": start,
        "to_on": end,
        "threshold_bps": threshold,
        "rows": rows,
        "totals": {
            "base_cents": base_total,
            "discount_cents": given_total,
            "kept_cents": base_total - given_total,
            "discount_bps": cc.bps(given_total, base_total),
        },
        "attention": sum(1 for row in rows if row["over_threshold"]),
    }
