"""Ticketing vocabularies: pass products, sales, gates, and scans.

Money is exact integer cents and points are exact integers; percent
rules are whole percents applied with round-half-up integer division
so a discount or commission never drifts by a cent. A product's age
band carries default age bounds (child 0-12, youth 13-17, adult
18-64, senior 65 and over) that a product may narrow or widen
explicitly, and its zone scope is either every zone or one named
zone. Validity is whole days counting the first day: a five-day
pass valid from 10 January runs through 14 January.
"""

from __future__ import annotations

PRODUCT_KINDS = ("day", "multi_day", "season", "points")
# Inclusive validity-day bounds per kind. A day pass is exactly one
# day; a points pass carries a window in which its points may be
# spent; a season pass spans the operating season.
KIND_VALIDITY_DAYS: dict[str, tuple[int, int]] = {
    "day": (1, 1),
    "multi_day": (2, 30),
    "season": (30, 366),
    "points": (1, 366),
}
MAX_PRODUCT_POINTS = 10_000
MAX_PRICE_CENTS = 10_000_000
PRODUCT_STATUSES = ("active", "retired")

AGE_BANDS = ("adult", "youth", "child", "senior")
# Default (minimum, maximum) age in whole years per band; a maximum
# of None means no upper bound. Age is measured on the sale date.
AGE_BAND_BOUNDS: dict[str, tuple[int, int | None]] = {
    "child": (0, 12),
    "youth": (13, 17),
    "adult": (18, 64),
    "senior": (65, None),
}
MAX_AGE_YEARS = 120

# Sales channels and the deepest discount each may offer, in whole
# percent off the list price. Partner sales also earn the partner a
# commission percent of the amount actually paid.
CHANNELS = ("window", "online", "partner")
CHANNEL_DISCOUNT_CAPS: dict[str, int] = {"window": 10, "online": 20, "partner": 30}
MAX_COMMISSION_PCT = 50

# Pass lifecycle. Expired is earned by the calendar (the sweep) and
# refunded by a refund; staff move a pass by hand only between
# active, suspended, and lost (a found pass returns to active).
PASS_STATUSES = ("active", "expired", "suspended", "refunded", "lost")
PASS_MANUAL_STATUSES = ("active", "suspended", "lost")
PASS_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("suspended", "lost", "expired", "refunded"),
    "suspended": ("active", "lost", "expired", "refunded"),
    "lost": ("active", "suspended"),
    "expired": (),
    "refunded": (),
}

# Gates sit in one zone and charge points passes a fixed cost per
# accepted scan. A second accepted scan of the same pass at the
# same gate inside the duplicate window is refused as a duplicate
# (a double tap or a passed-back card), never charged twice.
GATE_STATUSES = ("open", "closed")
MAX_GATE_POINTS_COST = 1_000
DEFAULT_DUPLICATE_WINDOW_MINUTES = 5
MAX_DUPLICATE_WINDOW_MINUTES = 240

SCAN_RESULTS = ("accepted", "refused")
SCAN_REASONS = (
    "ok",
    "expired",
    "suspended",
    "refunded",
    "lost",
    "not_yet_valid",
    "blackout",
    "wrong_zone",
    "points_exhausted",
    "duplicate_scan",
    "gate_closed",
)

REVENUE_GROUPINGS = ("product", "channel", "day")
MAX_EXPIRING_WITHIN_DAYS = 365
