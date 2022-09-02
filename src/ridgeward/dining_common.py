"""Shared mechanics for the dining modules.

Exact-cent tax in basis points, exact-cent bill splitting, and the
allergen/dietary set handling every menu item shares. The
round-half-up integer division and the date-range rule are reused
from the snowmaking commons rather than copied: they are the same
rules under a second name, and a second implementation would be a
second chance to drift by a cent.
"""

from __future__ import annotations

from datetime import datetime

from ridgeward import snowmaking_common, terrain_common, timeutil, validation
from ridgeward import ticketing_common as _ticketing
from ridgeward.errors import ValidationError

num = _ticketing.num
ratio_round = snowmaking_common.ratio_round
date_range = snowmaking_common.date_range
apply_updates = terrain_common.apply_updates
as_of_date = terrain_common.as_of_date


def tax_cents(taxable_cents: int, tax_bps: int) -> int:
    """Tax on an exact-cent amount at basis points, rounded half up.

    875 bps on 3,333 cents is 291.6375 cents of tax, charged as 292:
    the guest and the house each see the same whole-cent figure, and
    the tab total is taxable plus this tax plus tip, to the cent.
    """
    if taxable_cents <= 0 or tax_bps <= 0:
        return 0
    return ratio_round(taxable_cents * tax_bps, 10_000)


def split_shares(total_cents: int, ways: int) -> list[int]:
    """Split a total into exact-cent shares, remainder cents first.

    10,001 cents three ways is 3,334 + 3,334 + 3,333: the two
    remainder cents land one each on the first shares instead of
    vanishing into a rounded per-person figure, so the shares always
    sum back to the tab total exactly.
    """
    base, remainder = divmod(total_cents, ways)
    return [base + 1 if index < remainder else base for index in range(ways)]


def clean_set(values: tuple[str, ...], field: str, choices: tuple[str, ...]) -> str:
    """A validated allergen/dietary set, stored comma-joined.

    Stored in vocabulary order so two items carrying the same set
    store the same string; unknown values and repeats are refused
    rather than silently cleaned up, because an allergen list that
    quietly drops a typo is a safety problem, not a convenience.
    """
    seen: set[str] = set()
    for raw in values:
        value = raw.strip().lower()
        if value not in choices:
            raise ValidationError(
                f"{field} must be chosen from {', '.join(choices)}, got {raw!r}",
                code="invalid_choice",
            )
        if value in seen:
            raise ValidationError(f"{field} must not repeat {value}", code="duplicate_choice")
        seen.add(value)
    return ",".join(choice for choice in choices if choice in seen)


def stored_list(stored: object) -> list[str]:
    """A stored comma-joined set as the list guests and cooks read."""
    text = str(stored or "")
    return text.split(",") if text else []


def moment(value: str | None, field: str) -> datetime:
    """An optional dining timestamp defaulting to now (UTC)."""
    return timeutil.parse_datetime(value, field) if value else timeutil.now_utc()


def require_reason(reason: str | None, action: str) -> str:
    """Comps, voids, cancellations, and waste always say why."""
    text = validation.optional_text(reason, "reason", max_length=300)
    if not text:
        raise ValidationError(f"a reason is required to {action}", code="reason_required")
    return text
