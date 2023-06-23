"""Commerce vocabularies: the revenue areas and ageing buckets.

Commerce is a read-only lens over the trading areas; it owns no
tables. Every figure it states is exact integer cents (or points,
guests, nights) taken from the owning area's own definitions, so
a commerce total can always be traced back to the area report
that produced it. Rates are basis points, rounded half up on
magnitude so a negative margin mirrors a positive one.
"""

from __future__ import annotations

# The trading areas in the order reconciliation states them:
# mountain access first, then food, beds, and the rest.
AREAS = (
    "ticketing",
    "retail",
    "dining",
    "lodge",
    "banquet",
    "spa",
    "school",
    "rentals",
    "tours",
    "parking",
    "events",
    "kids",
)

# Ageing buckets in days, as (label, oldest day still inside).
# The last bucket is open-ended.
AGE_BUCKETS = (
    ("0_7", 7),
    ("8_30", 30),
    ("31_90", 90),
    ("91_plus", None),
)

# Lead-time buckets in days between booking and service.
LEAD_BUCKETS = (
    ("same_day", 0),
    ("1_7", 7),
    ("8_30", 30),
    ("31_90", 90),
    ("91_plus", None),
)

# Banquet conversion groupings.
BANQUET_GROUPS = ("kind", "space", "package")

# Ticket yield groupings.
TICKET_GROUPS = ("channel", "product")
