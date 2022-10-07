"""Shared mechanics for the retail modules.

Exact-cent line money -- gross, whole-percent discount, tax in
basis points rounded half up -- lives here once so the till, the
receipt, returns, and the revenue report all argue from the same
figures. The tax rounding, timestamps, coded-register creation,
and update mechanics are reused from the dining commons rather
than copied: they are the same rules under a second name, and a
second implementation would be a second chance to drift by a cent.
"""

from __future__ import annotations

from typing import NoReturn

from ridgeward import dining_common as _dining
from ridgeward.errors import ConflictError

num = _dining.num
ratio_round = _dining.ratio_round
date_range = _dining.date_range
apply_updates = _dining.apply_updates
as_of_date = _dining.as_of_date
tax_cents = _dining.tax_cents
moment = _dining.moment
require_reason = _dining.require_reason
create_coded = _dining.create_coded
mapped_getter = _dining.mapped_getter
clean_name = _dining.clean_name
clean_notes = _dining.clean_notes
list_params = _dining.list_params

# The exact-cent money keys every sale line, sale, and report
# carries, in receipt order.
MONEY_KEYS = (
    "gross_cents",
    "discount_cents",
    "taxable_cents",
    "tax_cents",
    "total_cents",
    "cost_cents",
    "margin_cents",
)


def signed_ratio(numerator: int, denominator: int) -> int:
    """Half-up integer division that keeps the numerator's sign.

    Margins can run negative on a clearance line; rounding the
    absolute value and restoring the sign keeps -1.5 at -2, the
    mirror of the positive rule, instead of flooring toward zero.
    """
    if denominator <= 0:
        return 0
    rounded = ratio_round(abs(numerator), denominator)
    return -rounded if numerator < 0 else rounded


def margin_bps(margin_cents: int, base_cents: int) -> int:
    """Margin as exact basis points of a base amount, signed."""
    return signed_ratio(margin_cents * 10_000, base_cents) if base_cents > 0 else 0


def line_money(
    quantity: int, unit_price_cents: int, unit_cost_cents: int, discount_pct: int, tax_bps: int
) -> dict[str, int]:
    """The exact-cent money block one sale line carries.

    Discount comes off before tax and rounds half up per line, tax
    rounds half up on the discounted amount at the product's
    basis-point rate, and cost rides along so margin is the
    discounted revenue less cost, never the shelf price less cost.
    """
    gross = quantity * unit_price_cents
    discount = ratio_round(gross * discount_pct, 100) if discount_pct else 0
    taxable = gross - discount
    tax = tax_cents(taxable, tax_bps)
    cost = quantity * unit_cost_cents
    return {
        "gross_cents": gross,
        "discount_cents": discount,
        "taxable_cents": taxable,
        "tax_cents": tax,
        "total_cents": taxable + tax,
        "cost_cents": cost,
        "margin_cents": taxable - cost,
    }


def refuse(message: str, code: str) -> NoReturn:
    """Refuse a retail mutation with a stable conflict code.

    Every domain refusal in the retail modules -- a shop that
    cannot open, a shelf that cannot fill a line, a return
    outside its window -- goes through here so the typed error
    and its exit code are stated once.
    """
    raise ConflictError(message, code=code)
