"""Guest-services vocabularies: lost property, feedback, access, groups.

Money is exact integer cents and every duration is whole minutes,
hours, or days; nothing here is a float. A lost item is valuable
when its kind is one guests cannot shrug off (phone, wallet, keys,
card, document) or its estimated value reaches 10,000 cents, and
valuable items need a supervisor note before they leave storage.
Retention runs whole days from the found date: an item found on
1 January with thirty retention days may first be disposed of on
31 January, never while a claim stands. Feedback severities carry
exact response and resolution SLA hours counted from receipt.
Accessibility kinds say what confirmation needs: a guide for
lessons and tours, linked inventory for sit-ski and equipment.
Group chaperone ratios are guests per chaperone, rounded up, and
bundle discounts are whole percents of the exact-cent subtotal.
"""

from __future__ import annotations

LOST_KINDS = (
    "phone",
    "wallet",
    "keys",
    "card",
    "document",
    "glove",
    "goggles",
    "helmet",
    "ski",
    "snowboard",
    "pole",
    "bag",
    "clothing",
    "other",
)
VALUABLE_KINDS = ("phone", "wallet", "keys", "card", "document")
VALUABLE_VALUE_CENTS = 10_000
MAX_ESTIMATED_VALUE_CENTS = 100_000_000
# Default whole retention days per kind; staff may override per item.
RETENTION_DAYS: dict[str, int] = {
    "phone": 90,
    "wallet": 90,
    "keys": 90,
    "card": 90,
    "document": 90,
    "glove": 30,
    "goggles": 30,
    "helmet": 60,
    "ski": 60,
    "snowboard": 60,
    "pole": 30,
    "bag": 60,
    "clothing": 30,
    "other": 30,
}
MIN_RETENTION_DAYS = 1
MAX_RETENTION_DAYS = 365
# Returned is earned by a proof-matched claim first; disposed is
# earned by retention elapsing with no claim standing.
LOST_STATUSES = ("stored", "claimed", "returned", "disposed")
DISPOSAL_METHODS = ("donated", "recycled", "destroyed", "transferred")

FEEDBACK_KINDS = ("praise", "feedback", "complaint")
FEEDBACK_CHANNELS = ("in_person", "phone", "email", "online", "survey", "social")
FEEDBACK_CATEGORIES = (
    "lifts",
    "grooming",
    "staff",
    "facilities",
    "food",
    "safety",
    "ticketing",
    "lessons",
    "other",
)
SEVERITIES = ("low", "normal", "high", "critical")
# Exact SLA hours from receipt, per severity.
SLA_RESPONSE_HOURS: dict[str, int] = {"critical": 2, "high": 8, "normal": 24, "low": 72}
SLA_RESOLUTION_HOURS: dict[str, int] = {"critical": 24, "high": 72, "normal": 168, "low": 336}
# Closed is earned: a complaint closes only after a response stands.
FEEDBACK_STATUSES = ("open", "responded", "escalated", "closed")
MAX_ESCALATION_LEVEL = 3
MIN_SATISFACTION_SCORE = 1
MAX_SATISFACTION_SCORE = 5

ACCESS_KINDS = ("adaptive_lesson", "sit_ski", "adaptive_equipment", "guided_tour")
GUIDE_REQUIRED_KINDS = ("adaptive_lesson", "guided_tour")
EQUIPMENT_REQUIRED_KINDS = ("sit_ski", "adaptive_equipment")
ACCESS_STATUSES = ("requested", "assigned", "confirmed", "completed", "cancelled", "no_show")
ACCESS_ADVANCE_STATUSES = ("confirmed", "completed", "cancelled", "no_show")
# Live requests hold their guide and their linked inventory; a
# completed, cancelled, or no-show request holds neither.
ACCESS_LIVE_STATUSES = ("requested", "assigned", "confirmed")
ACCESS_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "requested": ("confirmed", "cancelled"),
    "assigned": ("confirmed", "cancelled"),
    "confirmed": ("completed", "cancelled", "no_show"),
    "completed": (),
    "cancelled": (),
    "no_show": (),
}
MIN_ACCESS_MINUTES = 15
MAX_ACCESS_MINUTES = 720
MAX_COMPANIONS = 10

GROUP_KINDS = ("school", "corporate", "community", "club")
# Guests one chaperone may cover; the requirement rounds up, so a
# school group of 21 needs three chaperones, never two.
CHAPERONE_RATIOS: dict[str, int] = {"school": 10, "corporate": 25, "community": 15, "club": 20}
GROUP_STATUSES = ("booked", "confirmed", "completed", "cancelled")
GROUP_ADVANCE_STATUSES = ("confirmed", "completed", "cancelled")
# Confirmed is earned by meeting the chaperone ratio.
GROUP_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "booked": ("confirmed", "cancelled"),
    "confirmed": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}
# (minimum headcount, whole discount percent off the bundle subtotal),
# deepest first; chaperones are never charged for bundles.
GROUP_DISCOUNT_TIERS: tuple[tuple[int, int], ...] = ((50, 10), (25, 5))
MAX_HEADCOUNT = 500
MAX_CHAPERONES = 200
MAX_BUNDLE_CENTS = 1_000_000
MIN_GROUP_HOURS = 1
MAX_GROUP_HOURS = 12
