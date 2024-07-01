"""Kids club money: sibling discounts, cancellation, late pickup.

Split from kids_common, which keeps age bands, carer ratios, and
the shared register mechanics. Every figure is exact cents: the
sibling discount rounds half up on the programme price, the
cancellation fee and refund sum to the enrolment total, and late
pickup charges per started block at the snapshotted rate.
"""

from __future__ import annotations

from datetime import date, datetime

from ridgeward import dining_common as dc
from ridgeward.vocab_kids import (
    CANCELLATION_TIERS,
    LATE_BLOCK_MINUTES,
    SIBLING_DISCOUNT_LATER_PCT,
    SIBLING_DISCOUNT_PCT,
)


def sibling_pct(prior_live_siblings: int) -> int:
    """Discount percent from live siblings already enrolled that day."""
    if prior_live_siblings >= 2:
        return SIBLING_DISCOUNT_LATER_PCT
    return SIBLING_DISCOUNT_PCT if prior_live_siblings == 1 else 0


def enrolment_money(price_cents: int, prior_live_siblings: int) -> dict[str, int]:
    """The exact-cent money block an enrolment is created with.

    9,999 cents with one sibling already enrolled is a 10 percent
    discount of 1,000 (999.9 rounded half up) and a total of
    8,999, with no cent created or lost between the figures.
    """
    pct = sibling_pct(prior_live_siblings)
    discount = dc.pct_of_cents(price_cents, pct)
    return {"discount_pct": pct, "discount_cents": discount, "total_cents": price_cents - discount}


def cancellation_terms(total_cents: int, session: date, cancelled_on: date) -> dict[str, int]:
    """Fee and refund for cancelling on one date before the session.

    Whole days remaining pick the tier -- free at least a day
    ahead, half kept on the session day -- the fee rounds half
    up on the enrolment total, and the refund is the rest, so
    fee plus refund always equals the total paid.
    """
    days_before = (session - cancelled_on).days
    fee_pct = next(pct for threshold, pct in CANCELLATION_TIERS if days_before >= threshold)
    fee = dc.pct_of_cents(total_cents, fee_pct)
    return {
        "days_before": days_before,
        "fee_pct": fee_pct,
        "cancellation_fee_cents": fee,
        "refund_cents": total_cents - fee,
    }


def late_terms(end_minute: int, rate_cents: int, checked_out: datetime) -> dict[str, int]:
    """Late pickup minutes, started blocks, and exact fee.

    The scheduled end is a minute after midnight on the session
    date; every started 15 minutes past it is one block at the
    snapshotted rate, so one minute late and fifteen minutes
    late cost the same and sixteen costs two blocks.
    """
    out_minute = checked_out.hour * 60 + checked_out.minute
    late_minutes = max(0, out_minute - end_minute)
    blocks = -(-late_minutes // LATE_BLOCK_MINUTES)
    return {
        "late_minutes": late_minutes,
        "late_blocks": blocks,
        "late_fee_cents": blocks * rate_cents,
    }
