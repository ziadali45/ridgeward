"""Forecast, scheduling, and asset vocabularies.

These tuples are the controlled values for avalanche forecasting,
patrol scheduling, and the equipment lifecycle (asset register,
procurement, recalls, and warranty claims). They live apart from the
core patrol vocabularies in ``vocab`` only to keep each module
readable; ``vocab`` re-exports every name here, so call sites keep
reading ``vocab.<NAME>`` and there is still one home per value.
"""

from __future__ import annotations

# Avalanche forecasting: regions, bulletins, danger ratings, problems.
# A suspended region keeps its history but cannot publish; a bulletin
# moves draft -> in_review -> published and then expires or is
# superseded, and can be withdrawn only before publication.
FORECAST_REGION_STATUSES = ("active", "suspended")
BULLETIN_STATUSES = (
    "draft",
    "in_review",
    "published",
    "expired",
    "superseded",
    "withdrawn",
)
BULLETIN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("in_review", "withdrawn"),
    "in_review": ("draft", "published", "withdrawn"),
    "published": ("expired", "superseded"),
    "expired": (),
    "superseded": (),
    "withdrawn": (),
}
# Elevation bands in the order a bulletin prints them, top first.
ELEVATION_BANDS = ("alpine", "treeline", "below_treeline")
# The five-step danger scale; the label is what the public reads.
DANGER_LABELS: dict[int, str] = {
    1: "low",
    2: "moderate",
    3: "considerable",
    4: "high",
    5: "extreme",
}
DANGER_TRENDS = ("rising", "steady", "falling")
AVALANCHE_PROBLEM_TYPES = (
    "wind_slab",
    "persistent_slab",
    "storm_slab",
    "wet_snow",
    "loose_dry",
    "loose_wet",
    "cornice",
    "glide",
)
# Compass aspects in canonical clockwise order for stored problem rows.
COMPASS_ASPECTS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
PROBLEM_LIKELIHOODS = ("unlikely", "possible", "likely", "almost_certain")
EVIDENCE_KINDS = (
    "snowpack",
    "weather",
    "avalanche_observation",
    "field_test",
    "forecast_discussion",
)
# A bulletin speaks for at most three days; evidence may look back two
# days before the window opens, since yesterday's pit informs today.
MAX_BULLETIN_HOURS = 72
EVIDENCE_LOOKBACK_HOURS = 48
MAX_PROBLEMS_PER_BULLETIN = 5
# Patrol scheduling: coverage requirements, availability, rest, plans.
SCHEDULE_ROLES = ("lead", "patroller", "medic", "dispatcher")
REQUIREMENT_STATUSES = ("active", "suspended")
SCHEDULE_PRIORITIES = ("low", "normal", "high", "critical")
# Lower rank fills first when seats compete for the same member.
SCHEDULE_PRIORITY_RANK: dict[str, int] = {"critical": 0, "high": 1, "normal": 2, "low": 3}
# Priorities whose unfilled seats block plan approval without --force.
SCHEDULE_BLOCKING_PRIORITIES = ("high", "critical")
WEEKDAY_CODES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
SCHEDULE_AVAILABILITY_KINDS = ("available", "unavailable", "preferred")
REST_RULE_SCOPES = ("global", "lead", "patroller", "medic", "dispatcher")
# Seeded as the global rest_rules row by migration 20; also the fallback
# if that row is ever absent, so the planner never guesses silently.
REST_DEFAULT_MIN_HOURS = 12
REST_DEFAULT_MAX_CONSECUTIVE_DAYS = 5
REST_DEFAULT_MAX_HOURS_7D = 48
PLAN_STATUSES = ("draft", "approved", "discarded")
PLAN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("approved", "discarded"),
    "approved": (),
    "discarded": (),
}
PLAN_SLOT_STATUSES = ("filled", "unfilled")
# Why a candidate was not picked for a seat, in evaluation order.
PLAN_REJECTION_CATEGORIES = ("unavailable", "no_cert", "overlap", "rest", "max_hours")
MAX_PLAN_DAYS = 14
# Equipment lifecycle: capital asset register and depreciation.
ASSET_STATUSES = ("in_service", "quarantined", "retired", "disposed")
DEPRECIATION_METHODS = ("straight_line", "declining_balance")
# A patrol asset depreciating over more than twenty years, or warranted
# for more than ten, is a data-entry error rather than a real register
# entry, so both horizons are refused instead of stored.
MAX_USEFUL_LIFE_MONTHS = 240
MAX_WARRANTY_MONTHS = 120
MAX_ASSET_COST_CENTS = 1_000_000_000

# Procurement: purchase orders move draft -> sent, receiving derives
# partially_received/received, and cancellation is only for orders that
# have taken no delivery yet.
PURCHASE_ORDER_STATUSES = (
    "draft",
    "sent",
    "partially_received",
    "received",
    "cancelled",
)
PURCHASE_ORDER_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("sent", "cancelled"),
    "sent": ("cancelled",),
    "partially_received": (),
    "received": (),
    "cancelled": (),
}

# Manufacturer recall notices and the warranty claims they often spawn.
RECALL_SEVERITIES = ("low", "medium", "high", "critical")
RECALL_STATUSES = ("open", "cleared")
WARRANTY_STATUSES = ("filed", "approved", "denied", "resolved")
WARRANTY_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "filed": ("approved", "denied"),
    "approved": ("resolved",),
    "denied": (),
    "resolved": (),
}
