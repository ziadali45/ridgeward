"""The area report modules commerce reads its definitions from.

Commerce never re-prices a booking: each trading area keeps its
own revenue definition in its own reports module, and the
commerce leaves that state those definitions side by side name
the whole set once, here, instead of restating the import list
in every leaf that reconciles across areas.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

from ridgeward import (
    banquet_reports,
    dining_revenue,
    event_reports,
    kids_revenue,
    lodge_revenue,
    parking_revenue,
    retail_reports,
    school_revenue,
    spa_reports,
    ticket_reports,
    tour_reports,
)

__all__ = [
    "banquet_reports",
    "dining_revenue",
    "event_reports",
    "kids_revenue",
    "lodge_revenue",
    "parking_revenue",
    "retail_reports",
    "revenue_leaf",
    "school_revenue",
    "spa_reports",
    "ticket_reports",
    "tour_reports",
]


def revenue_leaf(
    leaf: Callable[..., dict[str, object]], **options: str
) -> Callable[[sqlite3.Connection, str | None, str | None], dict[str, object]]:
    """One area's revenue leaf bound to its grouping, as data.

    The reconciliation and daily specs state only the area
    leaf and the grouping its definition is read by; the
    window binding every spec repeats lives here once.
    """
    return lambda conn, a, b: leaf(conn, **options, from_on=a, to_on=b)
