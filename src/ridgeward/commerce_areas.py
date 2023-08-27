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
from typing import Protocol

from ridgeward import (
    banquet_reports,
    dining_reports,
    event_reports,
    kids_reports,
    lodge_reports,
    parking_reports,
    retail_reports,
    school_reports,
    spa_reports,
    ticket_reports,
    tour_reports,
)

__all__ = [
    "banquet_reports",
    "dining_reports",
    "event_reports",
    "kids_reports",
    "lodge_reports",
    "parking_reports",
    "retail_reports",
    "revenue_leaf",
    "school_reports",
    "spa_reports",
    "ticket_reports",
    "tour_reports",
]


class _RevenueLeaf(Protocol):
    """An area reports module: revenue over an optional window."""

    def revenue(
        self, conn: sqlite3.Connection, **options: str | None
    ) -> dict[str, object]: ...


def revenue_leaf(
    module: _RevenueLeaf, **options: str
) -> Callable[[sqlite3.Connection, str | None, str | None], dict[str, object]]:
    """One area's revenue leaf bound to its grouping, as data.

    The reconciliation and daily specs state only the area and
    the grouping its definition is read by; the window binding
    every spec repeats lives here once.
    """
    return lambda conn, a, b: module.revenue(conn, **options, from_on=a, to_on=b)
