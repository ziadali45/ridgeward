"""Childcare and kids club vocabularies.

Ages are exact whole calendar months, money is exact integer
cents, and attendance is exact integer minutes. A child's age
band is derived from age in months on the session date, never
stored as a claim: the band fixes the room capacity ceiling and
the carer ratio (children per present carer) that gate both
opening a room and checking a child in.

Sibling discounts are whole percents of the snapshotted
programme price, rounded half up, so price minus discount is
the total to the cent. A late pickup fee is charged per started
15 minutes past the programme's scheduled end, at the exact-cent
rate snapshotted onto the enrolment, so repricing a programme
never rewrites a session already sold.
"""

from __future__ import annotations

# Age bands as (youngest months, oldest months, children per
# carer, largest room capacity). The youngest band is the
# strictest roster in the club; school-age juniors run looser.
AGE_BANDS: dict[str, tuple[int, int, int, int]] = {
    "infant": (6, 17, 3, 9),
    "toddler": (18, 35, 4, 12),
    "preschool": (36, 71, 8, 24),
    "junior": (72, 143, 12, 36),
}
AGE_BAND_NAMES = tuple(AGE_BANDS)
ROOM_STATUSES = ("closed", "open", "maintenance")
# Opening is earned (ratio-satisfying carers present, see
# kids_rooms); maintenance and closing are plain moves, except
# that a room with children present cannot close under them.
ROOM_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "closed": ("open", "maintenance"),
    "open": ("closed", "maintenance"),
    "maintenance": ("closed",),
}

PROGRAMME_KINDS = ("half_day", "full_day")
PROGRAMME_STATUSES = ("active", "retired")
# Session windows are minutes after midnight, exact. A half day
# runs at most five hours and a full day at least six, so the
# kind a parent bought is the day the child actually gets.
KIND_DURATION_MINUTES: dict[str, tuple[int, int]] = {
    "half_day": (60, 300),
    "full_day": (360, 720),
}
MAX_PRICE_CENTS = 1_000_000
MAX_LATE_FEE_CENTS = 100_000
MIN_AGE_MONTHS = 6
MAX_AGE_MONTHS = 143
LATE_BLOCK_MINUTES = 15

ENROLMENT_STATUSES = ("enrolled", "cancelled")
ENROLMENT_LIVE_STATUSES = ("enrolled",)
# The second live child of one guardian on one day earns 10
# percent off, the third and later 15; the first pays full.
SIBLING_DISCOUNT_PCT = 10
SIBLING_DISCOUNT_LATER_PCT = 15
# Cancellation by whole days before the session: free at least
# a day ahead, half the total kept on the day itself, refused
# once the session day has passed or the child checked in.
CANCELLATION_TIERS: tuple[tuple[int, int], ...] = ((1, 0), (0, 50))

PICKUP_STATUSES = ("active", "removed")
PICKUP_RELATIONSHIPS = ("parent", "guardian", "grandparent", "sibling", "nanny", "other")

CARER_ROLES = ("lead", "assistant")
CARER_STATUSES = ("present", "signed_out")
# Certifications a carer must hold, valid on the duty date. Every
# carer carries first aid; the lead in the room also carries the
# advanced medical ticket, because the lead is who a sick or
# injured child is handed to first.
CARER_CERTIFICATIONS: dict[str, tuple[str, ...]] = {
    "lead": ("first_aid", "advanced_medical"),
    "assistant": ("first_aid",),
}

ATTENDANCE_STATUSES = ("present", "checked_out")

INCIDENT_KINDS = ("incident", "illness", "injury", "behaviour", "other")
INCIDENT_SEVERITIES = ("minor", "moderate", "serious", "critical")

REVENUE_GROUPINGS = ("programme", "kind", "room", "day")
