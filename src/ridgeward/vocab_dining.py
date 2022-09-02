"""On-mountain dining vocabularies: venues, menus, tabs, and stock.

Money is exact integer cents, tax is exact basis points (875 means
8.75 percent, rounded half up to whole cents), and every measure --
seats, covers, party size, stock units, minutes -- is an exact
integer. Nothing here is a float and nothing is silently rounded
except the one documented tax rounding.

A venue is only ``open`` while it can actually feed someone: opening
requires at least one available menu item, and 86-ing the last
available item of an open venue is refused rather than leaving an
open sign on an empty kitchen. ``seasonal`` venues take future
reservations and roster shifts but open no tabs; ``closed`` venues
take neither reservations nor tabs.

A tab is ``paid`` only when its payments cover its total; any
overpayment is recorded as change, never absorbed. Splitting a tab
divides the total into exact-cent shares whose remainder cents land
one each on the first shares, so the shares always sum to the total.
"""

from __future__ import annotations

VENUE_KINDS = ("restaurant", "cafe", "bar", "food_truck")
VENUE_STATUSES = ("open", "closed", "seasonal")
MAX_SEATS = 2_000

MENU_SERVICES = ("breakfast", "lunch", "dinner", "bar", "all_day")
# Service windows are minutes after midnight, exact integers, so a
# lunch menu running 11:00-15:30 is stored as 660 and 930.
MAX_MINUTE_OF_DAY = 1_440

ITEM_CATEGORIES = ("starter", "main", "side", "dessert", "drink")
MAX_ITEM_PRICE_CENTS = 1_000_000
MAX_PREP_MINUTES = 240
ALLERGENS = (
    "gluten",
    "dairy",
    "egg",
    "soy",
    "peanut",
    "tree_nut",
    "shellfish",
    "fish",
    "sesame",
    "mustard",
    "celery",
    "sulfites",
)
DIETARY_FLAGS = ("vegetarian", "vegan", "gluten_free", "dairy_free", "halal", "kosher")

RESERVATION_STATUSES = ("booked", "seated", "completed", "cancelled", "no_show")
# Booked parties seat, cancel, or no-show; seated parties complete.
# Completed, cancelled, and no-show are terminal history.
RESERVATION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "booked": ("seated", "cancelled", "no_show"),
    "seated": ("completed",),
    "completed": (),
    "cancelled": (),
    "no_show": (),
}
MAX_PARTY_SIZE = 200
MIN_RESERVATION_MINUTES = 15
MAX_RESERVATION_MINUTES = 480
DEFAULT_RESERVATION_MINUTES = 90

TAB_STATUSES = ("open", "paid", "voided")
MAX_COVERS = 200
MAX_TAX_BPS = 3_000
DEFAULT_TAX_BPS = 875
MAX_LINE_QUANTITY = 99
MAX_SPLIT_WAYS = 20
ADJUSTMENT_KINDS = ("comp", "tip", "void")
PAYMENT_METHODS = ("cash", "card", "room_charge", "voucher")
MAX_PAYMENT_CENTS = 10_000_000

INGREDIENT_UNITS = ("gram", "millilitre", "piece", "portion", "bottle")
MAX_STOCK_UNITS = 10_000_000
MAX_UNIT_COST_CENTS = 1_000_000
# Stock movements: ordinary adjustments move stock either way, while
# the waste family only ever removes it and carries a reason.
ADJUSTMENT_MOVEMENT_KINDS = ("receive", "use", "count_correction", "transfer_in", "transfer_out")
WASTE_KINDS = ("waste", "spoilage", "breakage", "expired")

ROSTER_ROLES = ("server", "cook", "bartender", "host", "manager", "barista")
MAX_ROSTER_SHIFT_HOURS = 16

REVENUE_GROUPINGS = ("venue", "day")
