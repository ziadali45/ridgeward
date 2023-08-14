"""The area report modules commerce reads its definitions from.

Commerce never re-prices a booking: each trading area keeps its
own revenue definition in its own reports module, and the
commerce leaves that state those definitions side by side name
the whole set once, here, instead of restating the import list
in every leaf that reconciles across areas.
"""

from __future__ import annotations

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
    "school_reports",
    "spa_reports",
    "ticket_reports",
    "tour_reports",
]
