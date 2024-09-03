"""Dining tab settlement: payments and exact-cent splits.

A payment settles the tab only when payments cover the total,
with any overpayment recorded as change; splitting divides the
total into exact-cent shares, remainder cents first.
"""

from __future__ import annotations

import sqlite3

from ridgeward import dining_common as dc
from ridgeward import dining_tabs, timeutil, validation
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.vocab_dining import MAX_PAYMENT_CENTS, MAX_SPLIT_WAYS, PAYMENT_METHODS


def pay_tab(
    store: Store,
    actor: str,
    code: str,
    *,
    amount_cents: int,
    method: str = "card",
    reference: str = "",
    paid_at: str | None = None,
) -> dict[str, object]:
    """Take a payment; the tab earns ``paid`` only when covered.

    Partial payments leave the tab open with an exact balance, and
    an overpayment settles it with the excess recorded as change.
    """
    amount = validation.require_int(
        amount_cents, "amount_cents", minimum=1, maximum=MAX_PAYMENT_CENTS
    )
    clean_method = validation.require_choice(method, "method", PAYMENT_METHODS)
    when = dc.moment(paid_at, "paid_at")
    when_text = timeutil.format_datetime(when)
    with store.write_transaction():
        tab = dining_tabs.get_tab(store.conn, code)
        dining_tabs.require_open_tab(tab, "take payments")
        if dc.num(tab, "line_count") == 0:
            raise ConflictError(f"tab {tab['code']} has no items to pay for", code="tab_empty")
        store.insert_audited(
            actor,
            "create",
            "dining_tab_payment",
            "INSERT INTO dining_tab_payments(tab_id, method, amount_cents, "
            "reference, paid_at, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                tab["id"],
                clean_method,
                amount,
                validation.optional_text(reference, "reference", max_length=80),
                when_text,
                timeutil.now_stamp(),
                timeutil.now_stamp(),
            ),
            {"tab": tab["code"], "method": clean_method, "amount_cents": amount},
        )
        fresh = dining_tabs.get_tab(store.conn, str(tab["code"]))
        fresh = dining_tabs.settle_if_covered(store, actor, fresh, when_text)
    fresh["payment_cents"] = amount
    fresh["payment_method"] = clean_method
    return fresh


def split_tab(conn: sqlite3.Connection, code: str, *, ways: int) -> dict[str, object]:
    """Exact-cent shares of a tab total, remainder cents first."""
    clean_ways = validation.require_int(ways, "ways", minimum=2, maximum=MAX_SPLIT_WAYS)
    tab = dining_tabs.get_tab(conn, code)
    if tab["status"] == "voided":
        raise ConflictError(f"tab {tab['code']} is voided; nothing to split", code="tab_voided")
    shares = dc.split_shares(dc.num(tab, "total_cents"), clean_ways)
    return {
        "tab_code": tab["code"],
        "venue_code": tab["venue_code"],
        "status": tab["status"],
        "covers": tab["covers"],
        "ways": clean_ways,
        "total_cents": tab["total_cents"],
        "paid_cents": tab["paid_cents"],
        "balance_cents": tab["balance_cents"],
        "shares_cents": shares,
        "shares_total_cents": sum(shares),
    }
