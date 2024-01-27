"""Tour booking money: discounts, cancellation tiers, settlement.

Exact-cent money for every booking area that reuses the tour rules:
group-discount pricing, cancellation fee/refund tiers, notice-based
cancellation, and the settled-cancellation status move that writes
the refund figures beside the status. ``tour_common`` re-exports
these names; guide qualification, overlap, and manifest mechanics
stay there.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from ridgeward import dining_common as dc
from ridgeward import records, timeutil
from ridgeward.store import Store
from ridgeward.vocab_tour import CANCELLATION_TIERS, GROUP_DISCOUNT_TIERS


def discount_pct(party_size: int) -> int:
    """Group discount percent for a party: 10 from eight, 5 from five."""
    for threshold, pct in GROUP_DISCOUNT_TIERS:
        if party_size >= threshold:
            return pct
    return 0


def booking_money(unit_price_cents: int, party_size: int) -> dict[str, int]:
    """The exact-cent money block a booking is created with.

    Gross is the snapshotted per-guest price times party size, the
    group discount rounds half up on that gross, and the total is
    what remains: 9,999 cents for six guests is 59,994 gross, a
    5 percent discount of 3,000 (2,999.7 rounded up), and a total
    of 56,994, with no cent created or lost between the figures.
    """
    gross = unit_price_cents * party_size
    pct = discount_pct(party_size)
    discount = dc.pct_of_cents(gross, pct)
    return {
        "gross_cents": gross,
        "discount_pct": pct,
        "discount_cents": discount,
        "total_cents": gross - discount,
    }


def cancellation_terms(
    total_cents: int, starts_at: datetime, cancelled_at: datetime
) -> dict[str, int]:
    """Fee and refund for cancelling at one moment before departure.

    Whole hours remaining pick the tier -- free at 72 or more, a
    quarter kept from 24, half inside the last day -- the fee
    rounds half up on the booking total, and the refund is the
    rest, so fee plus refund always equals the total paid.
    """
    hours_before = int((starts_at - cancelled_at).total_seconds()) // 3_600
    return notice_cancellation(
        total_cents, notice=hours_before, notice_key="hours_before", tiers=CANCELLATION_TIERS
    )


def fee_terms(
    base_cents: int,
    fee_pct: int,
    *,
    paid_cents: int | None = None,
    due_key: str | None = None,
) -> dict[str, int]:
    """Fee, refund, and amount due for one settlement percent.

    The fee rounds half up on the base; the refund is what was
    paid beyond the fee and the amount due is the fee beyond
    what was paid, so the two are never both non-zero. Without
    a paid figure the whole base counts as paid.
    """
    fee = dc.pct_of_cents(base_cents, fee_pct)
    paid = base_cents if paid_cents is None else paid_cents
    terms = {
        "fee_pct": fee_pct,
        "cancellation_fee_cents": fee,
        "refund_cents": max(0, paid - fee),
    }
    if due_key is not None:
        terms[due_key] = max(0, fee - paid)
    return terms


def notice_cancellation(
    total_cents: int,
    *,
    notice: int,
    notice_key: str,
    tiers: tuple[tuple[int, int], ...],
    paid_cents: int | None = None,
    due_key: str | None = None,
) -> dict[str, int]:
    """Cancellation terms picked by whole hours or days of notice."""
    fee_pct = next(pct for threshold, pct in tiers if notice >= threshold)
    return {
        notice_key: notice,
        **fee_terms(total_cents, fee_pct, paid_cents=paid_cents, due_key=due_key),
    }


def settle_status(
    store: Store,
    actor: str,
    *,
    table: str,
    entity: str,
    record: dict[str, object],
    status: str,
    reason: str,
    terms: dict[str, int],
    at_text: str,
    extra_columns: dict[str, object] | None = None,
    extra_detail: dict[str, object] | None = None,
) -> None:
    """Settle a cancelled or no-show booking, audited with money.

    Table and entity come only from literal call sites; the table
    and column names are identifier-checked and every value stays
    bound. Extra columns land between the refund and the settled
    stamp, extra detail after the money.
    """
    columns: dict[str, object] = {
        "status": status,
        "status_reason": reason,
        "cancellation_fee_cents": terms["cancellation_fee_cents"],
        "refund_cents": terms["refund_cents"],
        **(extra_columns or {}),
        "settled_at": at_text,
    }
    records.audited_update(
        store,
        actor,
        table=table,
        entity=entity,
        record=record,
        updates=columns,
        detail={
            "code": record["code"],
            "from": record["status"],
            "to": status,
            "reason": reason,
            "cancellation_fee_cents": terms["cancellation_fee_cents"],
            "refund_cents": terms["refund_cents"],
            **(extra_detail or {}),
        },
        action="status",
    )


def settled_canceller(
    table: str,
    entity: str,
    terms: Callable[[dict[str, object], datetime, datetime], dict[str, int]],
) -> Callable[[Store, str, dict[str, object], str, datetime, datetime], dict[str, object]]:
    """A booking canceller settling through the area terms.

    The area states only how its fee and refund derive from the
    booking and the notice window; the settled write and the
    terms echo back to the caller live here once.
    """

    def cancel(
        store: Store,
        actor: str,
        booking: dict[str, object],
        reason: str,
        settled_at: datetime,
        starts: datetime,
    ) -> dict[str, object]:
        settled_terms = terms(booking, starts, settled_at)
        settle_status(
            store,
            actor,
            table=table,
            entity=entity,
            record=booking,
            status="cancelled",
            reason=reason,
            terms=settled_terms,
            at_text=timeutil.format_datetime(settled_at),
        )
        return dict(settled_terms)

    return cancel
