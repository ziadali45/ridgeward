"""Lodging vocabularies: properties, rooms, stays, housekeeping.

Money is exact integer cents and a season multiplier is exact
basis points, so a nightly rate is the room type's base rate
times the covering season's bps over 10,000, rounded half up
per night; the reservation total is the sum of those nightly
rates, never a rounded average. A reservation is ``confirmed``
only as an earned state: the deposit rule (25 percent of the
room total, half up) is met, the property is open, the room
type is active, and a physical room of that type is still
free on every night. A room is ``ready`` only as an earned
state too: a housekeeping task for it was cleaned and then
passed inspection; no manual status move can assert it.
"""

from __future__ import annotations

PROPERTY_KINDS = ("hotel", "lodge", "chalet", "hostel", "apartment")
PROPERTY_STATUSES = ("open", "closed", "maintenance", "retired")
# Maintenance returns through ``closed`` so reopening is a
# deliberate move; retiring a property is terminal.
PROPERTY_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("closed", "maintenance", "retired"),
    "closed": ("open", "maintenance", "retired"),
    "maintenance": ("closed", "retired"),
    "retired": (),
}

BED_KINDS = ("single", "twin", "double", "queen", "king", "bunk", "sofa_bed")
ROOM_TYPE_STATUSES = ("active", "retired")
MAX_ROOM_TYPE_CAPACITY = 12
MAX_BASE_RATE_CENTS = 2_000_000

ROOM_FEATURES = (
    "ensuite",
    "balcony",
    "fireplace",
    "kitchenette",
    "accessible",
    "ski_storage",
    "lake_view",
    "mountain_view",
    "bathtub",
    "workspace",
)
ROOM_STATUSES = ("dirty", "ready", "occupied", "maintenance", "out_of_service", "retired")
# Manual moves only: ``ready`` is earned by inspected cleaning
# and ``occupied`` by check-in, so neither is a manual target,
# and an occupied room leaves only through check-out.
ROOM_MANUAL_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "dirty": ("maintenance", "out_of_service", "retired"),
    "ready": ("dirty", "maintenance", "out_of_service", "retired"),
    "occupied": (),
    "maintenance": ("dirty", "out_of_service", "retired"),
    "out_of_service": ("dirty", "maintenance", "retired"),
    "retired": (),
}
MIN_FLOOR = -3
MAX_FLOOR = 60

# A season multiplies the base rate by bps/10,000: 10,000 is
# the base rate itself, 15,000 is one and a half times it.
MIN_MULTIPLIER_BPS = 1_000
MAX_MULTIPLIER_BPS = 50_000
MAX_SEASON_DAYS = 366

RESERVATION_STATUSES = ("held", "confirmed", "checked_in", "checked_out", "cancelled", "no_show")
# Moves the status command may make; check-in and check-out
# have their own commands because they assign and free rooms.
RESERVATION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "held": ("confirmed", "cancelled"),
    "confirmed": ("cancelled", "no_show"),
    "checked_in": (),
    "checked_out": (),
    "cancelled": (),
    "no_show": (),
}
# Statuses still holding a room-type night against inventory.
RESERVATION_LIVE_STATUSES = ("held", "confirmed", "checked_in")
MAX_NIGHTS = 90
MAX_PARTY_SIZE = 12
DEPOSIT_PCT = 25
# Cancellation fee tiers on whole days before the check-in
# date: free a week out, a quarter from three days, half at
# two days, three quarters the day before. Cancelling on or
# after the check-in date is refused outright.
CANCELLATION_TIERS: tuple[tuple[int, int], ...] = ((7, 0), (3, 25), (2, 50), (0, 75))
# A no-show keeps the whole first night: the room was held
# empty while it could have been resold.
NO_SHOW_FIRST_NIGHT_PCT = 100
CHECKIN_HOUR = 15
CHECKOUT_HOUR = 11
# Early check-in fee as a percent of the first night, by the
# arrival hour on the check-in date; from 15:00 it is free.
EARLY_FEE_TIERS: tuple[tuple[int, int], ...] = ((9, 50), (12, 25), (15, 10))
# Late check-out fee as a percent of the last night, by whole
# minutes past 11:00 on the check-out date; each further
# calendar day adds a whole last-night rate on top.
LATE_FEE_TIERS: tuple[tuple[int, int], ...] = ((60, 10), (240, 25), (420, 50))
LATE_FEE_MAX_PCT = 100

HOUSEKEEPING_KINDS = ("turnover", "stayover", "deep_clean", "turndown")
HOUSEKEEPING_STATUSES = ("pending", "in_progress", "cleaned", "inspected", "cancelled")
# ``cleaned`` back to ``pending`` is a failed inspection and
# states why; ``inspected`` is the pass that can earn ``ready``.
HOUSEKEEPING_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "pending": ("in_progress", "cancelled"),
    "in_progress": ("cleaned", "pending", "cancelled"),
    "cleaned": ("inspected", "pending"),
    "inspected": (),
    "cancelled": (),
}
HOUSEKEEPING_LIVE_STATUSES = ("pending", "in_progress", "cleaned")
HOUSEKEEPING_PRIORITIES = ("low", "normal", "high", "urgent")
MAX_ESTIMATED_MINUTES = 480
MAX_ACTUAL_MINUTES = 960
TURNOVER_ESTIMATED_MINUTES = 45

CHARGE_KINDS = (
    "minibar",
    "restaurant",
    "parking",
    "ski_rental",
    "laundry",
    "damage",
    "early_checkin",
    "late_checkout",
    "other",
)
# Early and late fees are rung by check-in/check-out only.
MANUAL_CHARGE_KINDS = tuple(
    kind for kind in CHARGE_KINDS if kind not in ("early_checkin", "late_checkout")
)
MAX_CHARGE_QUANTITY = 100
MAX_CHARGE_UNIT_CENTS = 1_000_000
PAYMENT_METHODS = ("card", "cash", "bank_transfer", "voucher")
MAX_PAYMENT_CENTS = 10_000_000
FOLIO_STATUSES = ("open", "settled")

REVENUE_GROUPINGS = ("property", "room_type", "day")
