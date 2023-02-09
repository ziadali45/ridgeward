"""Weddings and banquets vocabularies.

Money is exact integer cents and capacity is an exact guest
count per layout. A booking snapshots the space rental and the
package per-head price, so its total is rental plus per-head
times guests plus per-head menu upgrades times guests, to the
cent. The deposit schedule splits that total 25/50/25 with the
remainder cents on the last tranche, so the tranches always
sum back to the total exactly.

A booking is ``confirmed`` only as an earned state: the first
deposit tranche is paid, a member-linked coordinator is
assigned and active, staffing meets the exact server,
bartender, and chef ratios for the guest count, the space is
open and holds the guests in the chosen layout, and neither
space nor coordinator holds an overlapping event. A final
invoice is ``settled`` only as an earned state too: the event
completed and payments equal the invoice total to the cent.
"""

from __future__ import annotations

SPACE_KINDS = ("ballroom", "lodge", "terrace", "barn", "garden", "pavilion")
LAYOUTS = ("seated", "standing", "theatre", "cabaret")
# The capacity column each layout reads on a space record.
LAYOUT_CAPACITY_COLUMNS = {
    "seated": "seated_capacity",
    "standing": "standing_capacity",
    "theatre": "theatre_capacity",
    "cabaret": "cabaret_capacity",
}
SPACE_STATUSES = ("open", "closed", "maintenance", "retired")
# Maintenance returns through ``closed`` so reopening is a
# deliberate move; retiring is terminal.
SPACE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("closed", "maintenance", "retired"),
    "closed": ("open", "maintenance", "retired"),
    "maintenance": ("closed", "retired"),
    "retired": (),
}
MAX_SPACE_CAPACITY = 2_000
MAX_RENTAL_CENTS = 10_000_000

PACKAGE_KINDS = ("wedding", "corporate", "gala", "social")
PACKAGE_STATUSES = ("active", "retired")
INCLUSIONS = (
    "ceremony",
    "catering",
    "bar",
    "cake",
    "flowers",
    "music",
    "rentals",
    "lighting",
    "coordinator",
    "tasting",
)
MAX_PER_HEAD_CENTS = 1_000_000
MAX_MINIMUM_GUESTS = 2_000

COORDINATOR_SPECIALTIES = (
    "weddings",
    "corporate",
    "ceremony",
    "catering",
    "vendors",
    "timeline",
)
COORDINATOR_STATUSES = ("active", "leave", "retired")
COORDINATOR_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("leave", "retired"),
    "leave": ("active", "retired"),
    "retired": (),
}

EVENT_KINDS = ("wedding", "reception", "corporate", "gala", "social", "ceremony")
BOOKING_STATUSES = ("enquiry", "confirmed", "completed", "cancelled")
BOOKING_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "enquiry": ("confirmed", "cancelled"),
    "confirmed": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}
# Statuses that still hold the space (and coordinator) for
# overlap purposes: an enquiry is a tentative hold, a completed
# event held its slot, a cancellation frees both at once.
BOOKING_OCCUPYING_STATUSES = ("enquiry", "confirmed", "completed")
BOOKING_LIVE_STATUSES = ("enquiry", "confirmed")
MAX_GUESTS = 2_000
MAX_EVENT_MINUTES = 1_080

# Deposit schedule: whole percents of the total, due at
# booking, 90 days before the event, and 14 days before it.
# Confirmation is earned only once the first tranche is paid.
DEPOSIT_SCHEDULE_PCTS = (25, 50, 25)
DEPOSIT_DUE_DAYS_BEFORE = (None, 90, 14)
# Cancellation fee tiers on whole days before the start: a
# tenth kept from 180 days, a quarter from 90, half from 30,
# three quarters inside the last month. Cancelling at or
# after the start is refused outright.
CANCELLATION_TIERS: tuple[tuple[int, int], ...] = ((180, 10), (90, 25), (30, 50), (0, 75))

PAYMENT_KINDS = ("deposit", "installment", "final")
PAYMENT_METHODS = ("card", "transfer", "cash", "cheque")
MAX_PAYMENT_CENTS = 100_000_000

MENU_COURSES = ("starter", "main", "dessert", "drinks", "late_night")
MAX_MENU_UPGRADE_CENTS = 1_000_000

TASTING_OUTCOMES = ("pending", "approved", "changes_requested")
MAX_TASTING_ATTENDEES = 20
MAX_TASTING_FEE_CENTS = 1_000_000

VENDOR_KINDS = (
    "florist",
    "photographer",
    "videographer",
    "dj",
    "band",
    "cake",
    "officiant",
    "rentals",
    "transport",
    "decor",
)
VENDOR_STATUSES = ("booked", "confirmed")
MAX_VENDOR_FEE_CENTS = 100_000_000

MILESTONE_KINDS = (
    "contract",
    "deposit",
    "menu_final",
    "headcount",
    "seating",
    "vendor_final",
    "rehearsal",
    "payment_final",
    "other",
)

# Exact staffing ratios: one server per 15 guests, one
# bartender per 50, one chef per 75, each rounded up, so 121
# guests need 9 servers, 3 bartenders, and 2 chefs.
GUESTS_PER_SERVER = 15
GUESTS_PER_BARTENDER = 50
GUESTS_PER_CHEF = 75
MAX_STAFF_COUNT = 500

INVOICE_STATUSES = ("open", "settled")
REVENUE_GROUPINGS = ("space", "package", "kind", "month")
