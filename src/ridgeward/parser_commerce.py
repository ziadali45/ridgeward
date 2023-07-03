"""Argument definitions for the commerce group.

Each leaf is one data row in the shared spec language:
``--flag!`` required, ``--flag:int`` typed, ``--flag:CHOICES``
a vocab_commerce choice tuple, ``--flag:int=90`` a typed
default. Commerce leaves are reports only; nothing here
creates, moves, or settles a record in any trading area.
"""

from __future__ import annotations

import argparse
from typing import Any

from ridgeward import handlers_commerce as h
from ridgeward import vocab_commerce
from ridgeward.parser_terrain import add_spec_group

_LEAVES: tuple[tuple[str, str, Any, str], ...] = (
    (
        "reconciliation",
        "stated, refunded, other, and net cents per area; exits 1",
        h.cmd_reconciliation,
        "--from-on --to-on --area:AREAS",
    ),
    (
        "refund-ageing",
        "refunds aged by days since paid back; exits 1 past 90",
        h.cmd_refund_ageing,
        "--as-of --area:AREAS",
    ),
    (
        "discount-leakage",
        "discounts and comps in bps of base; exits 1 over threshold",
        h.cmd_discount_leakage,
        "--from-on --to-on --threshold-bps:int=2000",
    ),
    (
        "cancellation",
        "cancellations and no-shows by cohort; exits 1 over threshold",
        h.cmd_cancellation,
        "--from-on --to-on --threshold-bps:int=3000",
    ),
    (
        "payment-mix",
        "recorded payments by method; exits 1 on cash share",
        h.cmd_payment_mix,
        "--from-on --to-on --cash-threshold-bps:int=5000",
    ),
    (
        "daily-series",
        "net cents per day across areas; exits 1 on negative days",
        h.cmd_daily_series,
        "--from-on --to-on",
    ),
    (
        "lodge-yield",
        "occupancy, ADR, RevPAR per property; exits 1 if oversold",
        h.cmd_lodge_yield,
        "--from-on --to-on",
    ),
    (
        "banquet-conversion",
        "pipeline conversion and deposit coverage; exits 1",
        h.cmd_banquet_conversion,
        "--by:kind:BANQUET_GROUPS --from-on --to-on",
    ),
    (
        "loyalty-movement",
        "liability opening to closing; exits 1 on near expiry",
        h.cmd_loyalty_movement,
        "--from-on --to-on --point-value-cents:int=1",
    ),
    (
        "spa-yield",
        "therapist utilisation and net per shift hour; exits 1",
        h.cmd_spa_yield,
        "--from-on --to-on",
    ),
    (
        "tour-yield",
        "departure load and net per seat; exits 1 if overfull",
        h.cmd_tour_yield,
        "--from-on --to-on",
    ),
    (
        "parking-yield",
        "net per space-day per lot; exits 1 on negative lots",
        h.cmd_parking_yield,
        "--from-on --to-on",
    ),
    (
        "dining-yield",
        "revenue per seat-day and cover; exits 1 on no-shows",
        h.cmd_dining_yield,
        "--from-on --to-on",
    ),
    (
        "retail-stock-cover",
        "weeks of stock cover and dead stock; exits 1",
        h.cmd_retail_stock_cover,
        "--from-on --to-on",
    ),
    (
        "ticket-yield",
        "net yield per sale by channel/product; exits 1 on refusals",
        h.cmd_ticket_yield,
        "--by:channel:TICKET_GROUPS --from-on --to-on",
    ),
    (
        "event-fill",
        "capacity fill and fee collection per event; exits 1",
        h.cmd_event_fill,
        "--from-on --to-on",
    ),
    (
        "kids-yield",
        "enrolment fill vs room-day capacity; exits 1 if overfull",
        h.cmd_kids_yield,
        "--from-on --to-on",
    ),
    (
        "school-yield",
        "lesson fill and net per teaching hour; exits 1",
        h.cmd_school_yield,
        "--from-on --to-on",
    ),
    (
        "rental-yield",
        "fleet utilisation and net per item-day; exits 1 overdue",
        h.cmd_rental_yield,
        "--from-on --to-on",
    ),
    (
        "guest-impact",
        "feedback SLA, lost recovery, group spend; exits 1",
        h.cmd_guest_impact,
        "--from-on --to-on",
    ),
    (
        "deposit-exposure",
        "live bookings, balances, deposit shortfalls; exits 1",
        h.cmd_deposit_exposure,
        "--as-of",
    ),
    (
        "receivables-ageing",
        "open balances aged from service; exits 1 past 90",
        h.cmd_receivables_ageing,
        "--as-of",
    ),
    (
        "unused-value",
        "points, sessions, permits held unspent; exits 1",
        h.cmd_unused_value,
        "--as-of --point-value-cents:int=1",
    ),
    (
        "pipeline",
        "booked revenue by service month; exits 1 on empty months",
        h.cmd_pipeline,
        "--as-of --months:int=6",
    ),
    (
        "lead-time",
        "booking lead days per area; exits 1 on backdating",
        h.cmd_lead_time,
        "--from-on --to-on",
    ),
    (
        "summary",
        "window net and open obligations; exits 1 on attention",
        h.cmd_summary,
        "--as-of --from-on --to-on",
    ),
)


def add_commerce_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    add_spec_group(
        sub,
        name="commerce",
        help_text="commerce reports across ticketing, retail, dining, lodge, and more",
        dest="commerce_command",
        leaves=_LEAVES,
        vocab=vocab_commerce,
    )
