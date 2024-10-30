"""Commerce summary: one answer over every open obligation.

Split from ``commerce_forward``: lead-time shape stays
there, while the summary that rolls reconciliation, refund
ageing, deposits, receivables, unused value, loyalty, and
the booked pipeline into one attention count reads alone.
"""

from __future__ import annotations

import sqlite3

from ridgeward import commerce_common as cc
from ridgeward.commerce_pipeline import pipeline


def summary(
    conn: sqlite3.Connection, *, as_of: str | None = None, from_on: str | None = None,
    to_on: str | None = None
) -> dict[str, object]:
    """One commerce answer: window net and every open obligation.

    The window defaults to the anchor's calendar month.
    Reconciliation net, refund ageing, deposit shortfall,
    receivables, unused value near expiry, loyalty liability,
    and the six-month pipeline state side by side, each from
    its own leaf's derivation, with attention summed so the
    summary exits 1 whenever any part of it would.
    """
    import calendar

    from ridgeward import (
        commerce_exposure,
        commerce_loyalty,
        commerce_receivables,
        commerce_refund_ageing,
        commerce_revenue,
        commerce_unused,
    )

    anchor = cc.as_of_day(as_of)
    if from_on or to_on:
        start, end = cc.window(from_on, to_on)
    else:
        last_day = calendar.monthrange(anchor.year, anchor.month)[1]
        start = f"{anchor.year:04d}-{anchor.month:02d}-01"
        end = f"{anchor.year:04d}-{anchor.month:02d}-{last_day:02d}"
    day = cc.day_text(anchor)
    reconciled = commerce_revenue.reconciliation(conn, from_on=start, to_on=end)
    refunds = commerce_refund_ageing.refund_ageing(conn, as_of=day)
    deposits = commerce_exposure.deposit_exposure(conn, as_of=day)
    receivables = commerce_receivables.receivables_ageing(conn, as_of=day)
    unused = commerce_unused.unused_value(conn, as_of=day)
    booked = pipeline(conn, as_of=day, months=6)
    loyalty = (
        commerce_loyalty.loyalty_movement(conn, from_on=start, to_on=end) if start and end else {}
    )
    parts = {
        "reconciliation_attention": cc.num(reconciled, "attention"),
        "refund_ageing_attention": cc.num(refunds, "attention"),
        "deposit_attention": cc.num(deposits, "attention"),
        "receivables_attention": cc.num(receivables, "attention"),
        "unused_value_attention": cc.num(unused, "attention"),
        "pipeline_attention": cc.num(booked, "attention"),
        "loyalty_attention": cc.num(loyalty, "attention") if loyalty else 0,
    }
    return {
        "as_of": day,
        "from_on": start,
        "to_on": end,
        "net_cents": cc.num(cc.totals_of(reconciled), "net_cents"),
        "stated_cents": cc.num(cc.totals_of(reconciled), "stated_cents"),
        "refund_cents": cc.num(cc.totals_of(reconciled), "refund_cents"),
        "areas": reconciled["rows"],
        "deposit_shortfall_cents": cc.num(cc.totals_of(deposits), "deposit_shortfall_cents"),
        "receivables_cents": cc.num(cc.totals_of(receivables), "balance_cents"),
        "unused_value_cents": cc.num(cc.totals_of(unused), "value_cents"),
        "expiring_value_cents": cc.num(cc.totals_of(unused), "expiring_value_cents"),
        "loyalty_liability_cents": (cc.num(loyalty, "closing_liability_cents") if loyalty else 0),
        "pipeline_total_cents": cc.num(cc.totals_of(booked), "total_cents"),
        "pipeline_balance_cents": cc.num(cc.totals_of(booked), "balance_cents"),
        **parts,
        "attention": sum(parts.values()),
    }
