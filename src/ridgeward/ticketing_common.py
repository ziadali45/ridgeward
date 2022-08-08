"""Shared mechanics for the ticketing modules.

Exact-cent percent and pro-rata arithmetic, whole-year ages, and
small record accessors. The round-half-up integer division itself
is reused from ``snowmaking_common`` rather than copied: it is the
same rule under a second name.
"""

from __future__ import annotations

from datetime import date

from ridgeward import snowmaking_common, timeutil
from ridgeward.errors import ValidationError

ratio_round = snowmaking_common.ratio_round


def num(record: dict[str, object], key: str) -> int:
    """One integer field of a record dict, without stringly call sites."""
    return int(str(record[key]))


def pct_of_cents(amount_cents: int, pct: int) -> int:
    """A whole percent of an exact-cent amount, rounded half up."""
    return ratio_round(amount_cents * pct, 100)


def pro_rata_cents(amount_cents: int, remaining: int, total: int) -> int:
    """The remaining share of an amount, exact cents, half up.

    Refunds and points liability both value what is left of a pass
    this way: unused days over validity days, or the points balance
    over the points bought.
    """
    if total <= 0 or remaining <= 0:
        return 0
    return ratio_round(amount_cents * min(remaining, total), total)


def age_on(birth_date: date, on: date) -> int:
    """Whole years of age on a date; the birthday itself counts."""
    years = on.year - birth_date.year
    if (on.month, on.day) < (birth_date.month, birth_date.day):
        years -= 1
    return years


def optional_date(value: str | None, field: str) -> date | None:
    """An optional ISO date flag, parsed strictly when present."""
    return timeutil.parse_date(value, field) if value else None


def require_band_age(age: int, band: str, minimum: int, maximum: int | None) -> None:
    """Refuse a holder whose age at sale falls outside the band."""
    if age < minimum or (maximum is not None and age > maximum):
        bound = f"{minimum}-{maximum}" if maximum is not None else f"{minimum}+"
        raise ValidationError(
            f"holder age {age} is outside the {band} band ({bound})",
            code="age_outside_band",
        )


def day_span(valid_from: str, valid_until: str) -> int:
    """Inclusive whole days between two stored ISO dates."""
    start = timeutil.parse_stored_date(valid_from)
    return (timeutil.parse_stored_date(valid_until) - start).days + 1
