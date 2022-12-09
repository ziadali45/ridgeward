"""Spa and wellness centre vocabularies.

Money is exact integer cents and time is exact integer minutes.
A booking gross is the snapshotted treatment price times party
size; the member discount is a whole percent of that gross rounded
half up, and a redeemed package session covers the whole gross, so
gross minus discount plus retail add-ons is the total to the cent.
Cancellation and no-show fees are whole percents of that total on
the same rounding, and the refund is total minus fee.

A booking is ``confirmed`` only as an earned state: its therapist
is active, holds the qualification the treatment requires, is on
shift for the treatment plus its turnaround buffer, and neither
therapist nor room holds an overlapping booking inside that
buffer. A pool room is ``open`` only as an earned state too: the
latest water check on the day must be in range, and an
out-of-range check closes an open pool in the same transaction.
Water chemistry is exact integer tenths: chlorine and pH travel
as ``x10`` figures, never floats.
"""

from __future__ import annotations

ROOM_KINDS = ("treatment", "couples", "sauna", "pool", "hydro", "relaxation")
ROOM_ZONES = ("wet", "dry", "quiet", "thermal", "garden")
ROOM_STATUSES = ("open", "closed", "maintenance", "retired")
# Maintenance returns through ``closed`` so reopening a pool
# re-earns its water check; retiring is terminal.
ROOM_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("closed", "maintenance", "retired"),
    "closed": ("open", "maintenance", "retired"),
    "maintenance": ("closed", "retired"),
    "retired": (),
}
POOL_ROOM_KIND = "pool"
MAX_ROOM_CAPACITY = 40

TREATMENT_KINDS = ("massage", "facial", "body", "hydro", "manicure", "pedicure", "ritual")
TREATMENT_STATUSES = ("active", "retired")
MIN_DURATION_MINUTES = 15
MAX_DURATION_MINUTES = 480
MAX_PRICE_CENTS = 1_000_000
QUALIFICATIONS = (
    "massage",
    "facial",
    "hydrotherapy",
    "nail",
    "body_wrap",
    "aromatherapy",
    "physiotherapy",
)
CONTRAINDICATIONS = (
    "pregnancy",
    "hypertension",
    "heart_condition",
    "diabetes",
    "skin_condition",
    "recent_surgery",
    "nut_allergy",
)
# Which room kinds may host each treatment kind. Hydro work lives
# in the wet rooms; nail work never takes a pool or sauna.
ROOM_KINDS_FOR_TREATMENT: dict[str, tuple[str, ...]] = {
    "massage": ("treatment", "couples", "relaxation"),
    "facial": ("treatment", "couples", "relaxation"),
    "body": ("treatment", "couples", "hydro"),
    "hydro": ("pool", "hydro"),
    "manicure": ("treatment", "relaxation"),
    "pedicure": ("treatment", "relaxation"),
    "ritual": ("treatment", "couples", "sauna", "relaxation"),
}

THERAPIST_STATUSES = ("active", "leave", "retired")
THERAPIST_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("leave", "retired"),
    "leave": ("active", "retired"),
    "retired": (),
}
# Turnaround minutes a therapist (and the room) stays occupied
# after a treatment ends: cleaning, laundry, and notes.
DEFAULT_TURNAROUND_MINUTES = 15
MAX_TURNAROUND_MINUTES = 120
MAX_SHIFT_MINUTES = 960

BOOKING_STATUSES = ("booked", "confirmed", "completed", "cancelled", "no_show")
BOOKING_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "booked": ("confirmed", "cancelled"),
    "confirmed": ("completed", "cancelled", "no_show"),
    "completed": (),
    "cancelled": (),
    "no_show": (),
}
# Statuses that still hold therapist and room for overlap
# purposes, including a treatment already given or missed.
BOOKING_OCCUPYING_STATUSES = ("booked", "confirmed", "completed", "no_show")
BOOKING_LIVE_STATUSES = ("booked", "confirmed")
MAX_PARTY_SIZE = 12
DISCOUNT_KINDS = ("none", "member", "package")
MEMBER_DISCOUNT_PCT = 10
# Cancellation fee tiers on whole hours before the start: free
# at 48 or more, a quarter from 24, half inside the last day.
# Cancelling at or after the start is refused outright. A
# redeemed package session returns only when the guest cancels
# at least 24 hours ahead; inside that window it is forfeited.
CANCELLATION_TIERS: tuple[tuple[int, int], ...] = ((48, 0), (24, 25), (0, 50))
PACKAGE_RETURN_HOURS = 24
NO_SHOW_FEE_PCT = 75

PACKAGE_STATUSES = ("active", "cancelled")
MAX_PACKAGE_SESSIONS = 100

ADDON_KINDS = ("retail", "refreshment", "rental", "other")
MAX_ADDON_QUANTITY = 50
MAX_ADDON_PRICE_CENTS = 500_000

# Water chemistry in exact tenths. Chlorine 1.0-3.0 mg/L and
# pH 7.2-7.8 keep a pool open; anything outside closes it.
CHLORINE_MIN_X10 = 10
CHLORINE_MAX_X10 = 30
PH_MIN_X10 = 72
PH_MAX_X10 = 78
MAX_CHLORINE_X10 = 100
MAX_PH_X10 = 140
MIN_TEMPERATURE_X10 = 100
MAX_TEMPERATURE_X10 = 450

# Operating minutes in a spa day, the utilisation denominator
# for rooms however their bookings are split.
OPERATING_MINUTES_PER_DAY = 720
REVENUE_GROUPINGS = ("treatment", "therapist", "room", "day")
