"""Guided tour and snowcat tour vocabularies.

Money is exact integer cents per guest and time is exact integer
minutes. A booking gross is the snapshotted per-guest price times
party size; the group discount is a whole percent of that gross
rounded half up to whole cents, so gross minus discount is the
total to the cent. Cancellation fees are whole percents of the
total on the same rounding, and the refund is total minus fee:
the two always sum back to what the guest paid.

A departure is ``confirmed`` only as an earned state: its guide
holds every certification the product kind requires, valid on the
departure date, at least one live booking is on the manifest, and
every live booking has a signed waiver. ``full`` is never stored;
it is derived from live guests against the capacity snapshotted
onto the departure when it was scheduled.
"""

from __future__ import annotations

PRODUCT_KINDS = ("snowcat", "guided_ski", "snowshoe", "night")
PRODUCT_STATUSES = ("active", "retired")
# Retiring stops new departures; it never rewrites scheduled ones,
# whose capacity and duration were snapshotted at scheduling time.
PRODUCT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("retired",),
    "retired": (),
}
MIN_DURATION_MINUTES = 30
MAX_DURATION_MINUTES = 720
MAX_CAPACITY = 60
MAX_PRICE_CENTS = 1_000_000
MIN_AGE_FLOOR = 0
MAX_MIN_AGE = 99
ABILITY_LEVELS = ("first_time", "beginner", "intermediate", "advanced", "expert")
ABILITY_RANK: dict[str, int] = {level: rank for rank, level in enumerate(ABILITY_LEVELS)}

# Certifications a guide must hold, valid on the departure date, per
# product kind. Backcountry ski guiding is the strictest roster on
# the mountain; a snowcat driver still carries patrol and first aid.
GUIDE_CERTIFICATIONS: dict[str, tuple[str, ...]] = {
    "snowcat": ("patrol", "first_aid"),
    "guided_ski": ("patrol", "first_aid", "avalanche_level_2"),
    "snowshoe": ("patrol", "avalanche_level_1"),
    "night": ("patrol", "first_aid", "avalanche_level_1"),
}
# Only snowcat departures take a vehicle, and it must be a snowcat
# in service both when scheduled and when the departure confirms.
VEHICLE_PRODUCT_KIND = "snowcat"

DEPARTURE_STATUSES = (
    "scheduled",
    "confirmed",
    "weather_hold",
    "departed",
    "completed",
    "cancelled",
)
# A weather hold can be placed before or after confirmation; the
# way back is always through ``scheduled``, so confirmation (guide
# qualification and waivers) is re-earned after the weather clears.
# ``departed`` is earned by a checked-in manifest with nobody left
# merely booked, and cancelling refunds every live booking in full.
DEPARTURE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "scheduled": ("confirmed", "weather_hold", "cancelled"),
    "confirmed": ("departed", "weather_hold", "cancelled"),
    "weather_hold": ("scheduled", "cancelled"),
    "departed": ("completed",),
    "completed": (),
    "cancelled": (),
}
# Statuses that still hold the guide (and vehicle) for overlap
# purposes, including a tour already out or already run.
DEPARTURE_OCCUPYING_STATUSES = ("scheduled", "confirmed", "weather_hold", "departed", "completed")
DEPARTURE_LIVE_STATUSES = ("scheduled", "confirmed", "weather_hold")

BOOKING_STATUSES = ("booked", "checked_in", "no_show", "cancelled")
# Checked-in guests are on the manifest and cannot cancel; a
# no-show keeps the whole total as its fee. Cancelled bookings
# carry the tier fee and refund that settled them.
BOOKING_LIVE_STATUSES = ("booked", "checked_in")
MAX_PARTY_SIZE = 60
MAX_YOUNGEST_AGE = 120
# Group discount tiers on party size: percent off the gross.
GROUP_DISCOUNT_TIERS: tuple[tuple[int, int], ...] = ((8, 10), (5, 5))
# Cancellation fee tiers on whole hours before departure start:
# at least 72 hours is free, then a quarter, then half inside a
# day. Cancelling at or after the start is refused outright.
CANCELLATION_TIERS: tuple[tuple[int, int], ...] = ((72, 0), (24, 25), (0, 50))

EQUIPMENT_KINDS = ("beacon", "shovel", "probe")
# Exact-cent replacement fee per lost unit, by kind. A beacon is
# the expensive half of the avalanche kit and prices like it.
LOSS_FEE_CENTS: dict[str, int] = {"beacon": 25_000, "shovel": 8_000, "probe": 12_000}
ISSUE_STATUSES = ("issued", "returned")

INCIDENT_KINDS = ("incident", "turnaround", "weather", "medical", "mechanical", "wildlife", "other")
INCIDENT_SEVERITIES = ("minor", "moderate", "serious", "critical")
MAX_TURNAROUND_MINUTES = 720

# A guide working more than this many tour minutes in one day is
# overloaded in the guide-load report, however the tours are split.
MAX_GUIDE_MINUTES_PER_DAY = 600
REVENUE_GROUPINGS = ("product", "kind", "day")
