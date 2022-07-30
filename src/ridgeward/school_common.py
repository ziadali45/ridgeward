"""Shared mechanics for the ski school and rental modules.

Exact integer money arithmetic, comma-list vocabularies (languages,
disciplines), and the rental period count. Date ranges and audited
field updates are reused from the snowmaking/terrain commons rather
than copied: they are the same rules under a second name.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from ridgeward import snowmaking_common, terrain_common, timeutil, validation, vocab_school
from ridgeward.errors import ValidationError

apply_updates = terrain_common.apply_updates
grouped_counts = terrain_common.grouped_counts
date_range = snowmaking_common.date_range
ratio_round = snowmaking_common.ratio_round


def csv_choices(value: str | None, field: str, choices: tuple[str, ...]) -> str:
    """A required comma list of distinct vocabulary values, stored joined.

    Order is the caller's order; duplicates and unknown values are
    refused rather than silently cleaned up.
    """
    text = validation.require_text(value, field, max_length=200)
    parts = [part.strip().lower() for part in text.split(",")]
    if any(not part for part in parts):
        raise ValidationError(f"{field} must not contain empty entries", code="invalid_choice")
    for part in parts:
        if part not in choices:
            raise ValidationError(
                f"{field} must be chosen from {', '.join(choices)}, got {part!r}",
                code="invalid_choice",
            )
    if len(set(parts)) != len(parts):
        raise ValidationError(f"{field} must not repeat a value", code="duplicate_choice")
    return ",".join(parts)


def csv_contains(stored: str, wanted: str) -> bool:
    return wanted in stored.split(",")


def fee_cents(total_cents: int, fee_pct: int) -> int:
    """The kept share of a booking total, round-half-up to whole cents."""
    return ratio_round(total_cents * fee_pct, 100)


def cancel_outcome(
    total_cents: int, fee_pct: int, starts_at: datetime, cancelled_at: datetime
) -> tuple[int, int, bool]:
    """(fee_cents, refund_cents, free) for cancelling at a moment.

    Free when the cancellation lands at least ``FREE_CANCEL_HOURS``
    before the lesson starts; inside that window the product's fee
    percent is kept and the rest refunded.
    """
    if starts_at - cancelled_at >= timedelta(hours=vocab_school.FREE_CANCEL_HOURS):
        return 0, total_cents, True
    fee = fee_cents(total_cents, fee_pct)
    return fee, total_cents - fee, False


def rental_periods(out_at: datetime, in_at: datetime) -> int:
    """Started 24-hour periods between out and in, at least one."""
    seconds = int((in_at - out_at).total_seconds())
    period = vocab_school.RENTAL_PERIOD_HOURS * 3600
    return max(1, -(-seconds // period))


def moment(value: str | None, field: str) -> datetime:
    """An optional timestamp defaulting to now (UTC, stored form)."""
    return timeutil.parse_datetime(value, field) if value else timeutil.now_utc()


def require_cents(value: int | None, field: str, maximum: int, *, minimum: int = 0) -> int:
    return validation.require_int(value, field, minimum=minimum, maximum=maximum)


def day_end_text(day: date) -> str:
    """The stored timestamp at the end of a day (next midnight)."""
    return timeutil.format_datetime(datetime.combine(day + timedelta(days=1), time.min))
