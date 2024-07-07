"""Lodge stay fees: deposit, cancellation, no-show, early and late.

Split from lodge_common, which keeps nightly pricing, per-night
inventory, and the register stems. Every fee here is exact cents
off a snapshotted night or total: the deposit that earns
confirmation, the cancellation tier against the deposit held,
the no-show first night, and the early/late stay tiers.
"""

from __future__ import annotations

from datetime import date, datetime

from ridgeward.ticketing_common import pct_of_cents
from ridgeward.tour_common import fee_terms, notice_cancellation
from ridgeward.vocab_lodge import (
    CANCELLATION_TIERS,
    CHECKIN_HOUR,
    CHECKOUT_HOUR,
    DEPOSIT_PCT,
    EARLY_FEE_TIERS,
    LATE_FEE_MAX_PCT,
    LATE_FEE_TIERS,
    NO_SHOW_FIRST_NIGHT_PCT,
)


def deposit_due_cents(room_total_cents: int) -> int:
    """The deposit that earns confirmation: 25 percent, half up."""
    return pct_of_cents(room_total_cents, DEPOSIT_PCT)


def cancellation_terms(
    room_total_cents: int, deposit_paid_cents: int, check_in: date, cancelled_at: datetime
) -> dict[str, int]:
    """Fee, refund, and balance for cancelling before check-in.

    Whole days between the cancellation date and the check-in
    date pick the tier; the fee is that percent of the whole
    room total, and the deposit held settles it first, so a
    fee above the deposit leaves an exact balance due instead
    of a negative refund.
    """
    days_before = (check_in - cancelled_at.date()).days
    return notice_cancellation(
        room_total_cents,
        notice=days_before,
        notice_key="days_before",
        tiers=CANCELLATION_TIERS,
        paid_cents=deposit_paid_cents,
        due_key="balance_due_cents",
    )


def no_show_terms(first_night_cents: int, deposit_paid_cents: int) -> dict[str, int]:
    """Fee, refund, and balance when a confirmed guest never arrives."""
    return fee_terms(
        first_night_cents,
        NO_SHOW_FIRST_NIGHT_PCT,
        paid_cents=deposit_paid_cents,
        due_key="balance_due_cents",
    )


def early_fee_cents(first_night_cents: int, arrived_at: datetime, check_in: date) -> int:
    """Early check-in fee: a tiered percent of the first night.

    Only the check-in date itself can be early; arriving on a
    later date is a late arrival and pays nothing extra, and
    from 15:00 on the day the room is simply the guest's.
    """
    if arrived_at.date() != check_in or arrived_at.hour >= CHECKIN_HOUR:
        return 0
    fee_pct = next(pct for hour, pct in EARLY_FEE_TIERS if arrived_at.hour < hour)
    return pct_of_cents(first_night_cents, fee_pct)


def late_fee_cents(last_night_cents: int, left_at: datetime, check_out: date) -> int:
    """Late check-out fee: tiered percent, plus whole extra days.

    Minutes past 11:00 on the check-out date pick the tier;
    each further calendar day adds a whole last-night rate,
    so leaving at 11:00 the next day costs exactly one more
    night and leaving at 13:00 costs that plus a quarter.
    """
    if left_at.date() < check_out:
        return 0
    extra_days = (left_at.date() - check_out).days
    minutes_late = (left_at.hour - CHECKOUT_HOUR) * 60 + left_at.minute
    if minutes_late <= 0:
        tier_pct = 0
    else:
        tier_pct = LATE_FEE_MAX_PCT
        for limit, pct in LATE_FEE_TIERS:
            if minutes_late <= limit:
                tier_pct = pct
                break
    return extra_days * last_night_cents + pct_of_cents(last_night_cents, tier_pct)
