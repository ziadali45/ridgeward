"""Retail shop vocabularies: shops, products, sales, and stock.

Money is exact integer cents and tax is exact basis points (875
means 8.75 percent, rounded half up to whole cents per sale line).
Discounts are whole percents with a hard cap, quantities and stock
are exact integer units, and nothing is a float. A sale is
``completed`` only when its payments cover its total, and stock
never goes negative: a line that cannot be filled from the shelf
is refused before anything is written.
"""

from __future__ import annotations

SHOP_KINDS = ("ski_shop", "souvenir", "apparel", "grocery", "demo_center")
SHOP_STATUSES = ("open", "closed", "seasonal")

PRODUCT_CATEGORIES = (
    "skis",
    "boots",
    "apparel",
    "accessories",
    "souvenirs",
    "food",
    "demo",
)
PRODUCT_STATUSES = ("active", "discontinued")
MAX_PRICE_CENTS = 5_000_000
MAX_COST_CENTS = 5_000_000
MAX_TAX_BPS = 3_000
DEFAULT_TAX_BPS = 875
MAX_STOCK_UNITS = 1_000_000

SALE_STATUSES = ("open", "completed", "voided")
# The discount cap is a wall, not a guideline: no sale line is ever
# discounted past half price, and anything past the staff rate
# states why on the receipt record.
MAX_DISCOUNT_PCT = 50
STAFF_DISCOUNT_PCT = 10
MAX_LINE_QUANTITY = 999
PAYMENT_METHODS = ("cash", "card", "gift_card", "room_charge")
MAX_PAYMENT_CENTS = 50_000_000

RETURN_CONDITIONS = ("restockable", "damaged")
RETURN_WINDOW_DAYS = 30

# Stock movements: sales and damage remove, returns and receipts
# add, counts and corrections may move either way with a reason.
ADJUSTMENT_KINDS = ("receive", "damage", "shrinkage", "correction", "transfer_in", "transfer_out")
SHRINKAGE_KINDS = ("damage", "shrinkage", "count_loss", "damaged_return")

SUPPLIER_STATUSES = ("active", "inactive")
MAX_LEAD_DAYS = 365

ORDER_STATUSES = ("open", "partial", "received")
MAX_ORDER_QUANTITY = 100_000

REVENUE_GROUPINGS = ("shop", "category", "day")
