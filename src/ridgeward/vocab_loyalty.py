"""Loyalty and membership programme vocabularies.

Points are exact integers, money is exact integer cents, and
multipliers are exact basis points (10,000 bps is 1.0x). A spend
earn starts from one point per 100 cents before multipliers; a
bonus earn starts from stated base points. The tier multiplier
of the tier derived at the earn date and the best campaign
multiplier covering that date and source apply together, with a
single half-up rounding at the end, so no point is created or
lost by rounding twice.

A member's tier is never stored or set: it is derived from
points earned in the rolling twelve months ending on the
as-of date, voided earns excluded, redeemed and expired lots
still counting as earn activity. When the window rolls past
old earns the tier downgrades at once on the next evaluation;
there is no grace period and no manual override. Redemption
is earned only against unexpired lots, consumed first-expiry
first, and the balance can never go negative.
"""

from __future__ import annotations

TIER_STATUSES = ("active", "retired")
TIER_TRANSITIONS: dict[str, tuple[str, ...]] = {"active": ("retired",), "retired": ()}
MAX_THRESHOLD_POINTS = 10_000_000
MIN_MULTIPLIER_BPS = 1_000
MAX_MULTIPLIER_BPS = 50_000
BASE_MULTIPLIER_BPS = 10_000
BENEFITS = (
    "priority_booking",
    "guest_pass",
    "free_rental",
    "lounge_access",
    "lesson_discount",
    "retail_discount",
    "early_lifts",
    "birthday_bonus",
)

MEMBER_STATUSES = ("active", "suspended", "closed")
MEMBER_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("suspended", "closed"),
    "suspended": ("active", "closed"),
    "closed": (),
}

REWARD_KINDS = (
    "lift_ticket",
    "rental",
    "lesson",
    "dining",
    "retail",
    "spa",
    "guest_pass",
    "other",
)
REWARD_STATUSES = ("active", "retired")
MAX_POINTS_COST = 10_000_000
MAX_VALUE_CENTS = 10_000_000

CAMPAIGN_STATUSES = ("active", "cancelled")
CAMPAIGN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("cancelled",),
    "cancelled": (),
}
MAX_CAMPAIGN_DAYS = 366

# Spend sources earn from exact cents spent; bonus sources earn
# from stated base points and record no spend.
# Spend kinds mirror the first reward kinds, plus lodging and
# a catch-all; guest passes and other rewards are not spend.
SPEND_SOURCES = (*REWARD_KINDS[:6], "lodging", "other_spend")
BONUS_SOURCES = ("referral", "birthday", "survey", "check_in", "goodwill")
EARN_SOURCES = (*SPEND_SOURCES, *BONUS_SOURCES)
EARN_STATUSES = ("posted", "voided")
# One base point per 100 cents of spend, before multipliers.
CENTS_PER_BASE_POINT = 100
MAX_SPEND_CENTS = 100_000_000
MAX_BASE_POINTS = 1_000_000
DEFAULT_EXPIRY_MONTHS = 24
MIN_EXPIRY_MONTHS = 1
MAX_EXPIRY_MONTHS = 60

REDEMPTION_STATUSES = ("completed", "cancelled")

# Qualification looks back this many calendar months, inclusive
# of the as-of date; downgrade risk projects this far ahead.
QUALIFICATION_MONTHS = 12
DOWNGRADE_PROJECTION_DAYS = 90
EXPIRY_WARNING_DAYS = 30
# Default liability valuation: one cent per outstanding point.
DEFAULT_POINT_VALUE_CENTS = 1
MAX_POINT_VALUE_CENTS = 1_000
MAX_EXPIRY_REPORT_DAYS = 3_650
