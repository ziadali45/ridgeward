"""Exact-cent depreciation arithmetic for the asset register.

A schedule always sums to the depreciable base (cost minus salvage):
straight-line puts the rounding remainder in the final month,
declining-balance plugs the final month down to salvage, and book
value never falls below salvage. Depreciation stops at retirement, so
a retired asset's book value is frozen at its retirement date.
"""

from __future__ import annotations

import calendar
from datetime import date

from ridgeward import timeutil
from ridgeward.errors import ValidationError


def add_months(day: date, months: int) -> date:
    """Shift a date by whole months, clamping the day to the month end."""
    total = day.year * 12 + (day.month - 1) + months
    year, month_index = divmod(total, 12)
    month = month_index + 1
    clamped = min(day.day, calendar.monthrange(year, month)[1])
    return date(year, month, clamped)


def months_elapsed(acquired: date, as_of: date) -> int:
    """Whole monthly anniversaries of acquisition reached by ``as_of``.

    Anniversaries clamp to month end exactly like schedule period ends,
    so an asset acquired on Jan 31 completes its first month on Feb 28.
    """
    elapsed = (as_of.year - acquired.year) * 12 + (as_of.month - acquired.month)
    elapsed = max(elapsed, 0)
    while elapsed and add_months(acquired, elapsed) > as_of:
        elapsed -= 1
    while add_months(acquired, elapsed + 1) <= as_of:
        elapsed += 1
    return elapsed


def _monthly_amounts(asset: dict[str, object]) -> list[int]:
    cost = int(str(asset["purchase_cost_cents"]))
    salvage = int(str(asset["salvage_cents"]))
    life = int(str(asset["useful_life_months"]))
    depreciable = cost - salvage
    if asset["depreciation_method"] == "straight_line":
        base = depreciable // life
        return [base] * (life - 1) + [depreciable - base * (life - 1)]
    amounts: list[int] = []
    book = cost
    for month in range(1, life + 1):
        if month == life:
            amount = book - salvage
        else:
            # Double-declining rate (2/life) on the opening book value,
            # rounded half-up to whole cents and capped at salvage.
            amount = (2 * book + life // 2) // life
            amount = max(amount, 1) if book > salvage else 0
            amount = min(amount, book - salvage)
        amounts.append(amount)
        book -= amount
    return amounts


def depreciation_schedule(asset: dict[str, object]) -> list[dict[str, object]]:
    acquired = timeutil.parse_stored_date(str(asset["acquired_on"]))
    cost = int(str(asset["purchase_cost_cents"]))
    rows: list[dict[str, object]] = []
    accumulated = 0
    for month, amount in enumerate(_monthly_amounts(asset), start=1):
        accumulated += amount
        rows.append(
            {
                "month": month,
                "period_end": timeutil.format_date(add_months(acquired, month)),
                "depreciation_cents": amount,
                "accumulated_cents": accumulated,
                "book_value_cents": cost - accumulated,
            }
        )
    return rows


def valuation(asset: dict[str, object], as_of: date) -> dict[str, object]:
    """Accumulated depreciation and book value of one asset as of a date."""
    acquired = timeutil.parse_stored_date(str(asset["acquired_on"]))
    if as_of < acquired:
        raise ValidationError(
            f"as_of {timeutil.format_date(as_of)} is before acquisition "
            f"{asset['acquired_on']} for asset {asset['code']}",
            code="date_before_acquisition",
        )
    effective = as_of
    if asset["retired_on"]:
        retired = timeutil.parse_stored_date(str(asset["retired_on"]))
        effective = min(as_of, retired)
    life = int(str(asset["useful_life_months"]))
    elapsed = min(months_elapsed(acquired, effective), life)
    accumulated = sum(_monthly_amounts(asset)[:elapsed])
    cost = int(str(asset["purchase_cost_cents"]))
    return {
        "as_of": timeutil.format_date(as_of),
        "months_elapsed": elapsed,
        "accumulated_depreciation_cents": accumulated,
        "book_value_cents": cost - accumulated,
        "fully_depreciated": accumulated == cost - int(str(asset["salvage_cents"])),
    }
