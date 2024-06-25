"""Tab money movements: comps, tips, voids, payments, and splits.

Comps subtract before tax and may not exceed the subtotal they
comp; tips add after tax and may be corrected downward but never
below zero; a void closes the whole tab, states why, and is
refused once any payment has landed. Every adjustment is audited
with the actor whatever their role -- authorization already gated
the mutation, and the trail names who did it either way. A payment
settles the tab only when payments cover the total, with any
overpayment recorded as change; splitting divides the total into
exact-cent shares, remainder cents first.
"""

from __future__ import annotations

import sqlite3

from ridgeward import dining_common as dc
from ridgeward import timeutil, validation
from ridgeward.dining_tabs import get_tab, require_open_tab, settle_if_covered
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.vocab_dining import (
    ADJUSTMENT_KINDS,
    MAX_PAYMENT_CENTS,
    MAX_SPLIT_WAYS,
    PAYMENT_METHODS,
)


def _require_adjustment_allowed(tab: dict[str, object], kind: str, amount: int) -> None:
    """Refuse a comp, tip, or void the tab state does not allow."""
    if kind == "comp":
        if amount <= 0:
            raise ValidationError("comp amount_cents must be positive", code="out_of_range")
        if dc.num(tab, "comp_cents") + amount > dc.num(tab, "subtotal_cents"):
            raise ConflictError(
                f"comp {amount} exceeds tab {tab['code']} subtotal "
                f"{tab['subtotal_cents']} less comps {tab['comp_cents']}",
                code="comp_exceeds_subtotal",
            )
    elif kind == "tip":
        if amount == 0:
            raise ValidationError("tip amount_cents must not be zero", code="out_of_range")
        if dc.num(tab, "tip_cents") + amount < 0:
            raise ConflictError(
                f"tip correction {amount} exceeds tab {tab['code']} tip {tab['tip_cents']}",
                code="tip_below_zero",
            )
    else:
        if amount != 0:
            raise ValidationError(
                "a void takes no amount_cents; it closes the whole tab",
                code="void_amount_not_allowed",
            )
        if dc.num(tab, "paid_cents") > 0:
            raise ConflictError(
                f"tab {tab['code']} has payments and cannot be voided",
                code="tab_has_payments",
            )


def adjust_tab(
    store: Store,
    actor: str,
    code: str,
    *,
    kind: str,
    amount_cents: int = 0,
    reason: str | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Comp, tip, or void an open tab, always audited with actor.

    A comp subtracts before tax and may not exceed the subtotal it
    comps; a tip adds after tax and may be corrected downward but
    never below zero; a void closes the whole tab, states why, and
    is refused once any payment has landed. No role check lives
    here: authorization already gated the mutation, and the audit
    trail names who did it either way.
    """
    clean_kind = validation.require_choice(kind, "kind", ADJUSTMENT_KINDS)
    amount = validation.require_int(
        amount_cents,
        "amount_cents",
        minimum=-MAX_PAYMENT_CENTS,
        maximum=MAX_PAYMENT_CENTS,
    )
    clean_reason = (
        dc.require_reason(reason, f"{clean_kind} a tab")
        if clean_kind in ("comp", "void")
        else validation.optional_text(reason, "reason", max_length=300)
    )
    when = dc.moment(at, "at")
    when_text = timeutil.format_datetime(when)
    with store.write_transaction():
        tab = get_tab(store.conn, code)
        require_open_tab(tab, f"be {clean_kind}ed" if clean_kind != "tip" else "take a tip")
        _require_adjustment_allowed(tab, clean_kind, amount)
        store.insert_audited(
            actor,
            clean_kind,
            "dining_tab_adjustment",
            "INSERT INTO dining_tab_adjustments(tab_id, kind, amount_cents, reason, "
            "at, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                tab["id"],
                clean_kind,
                amount,
                clean_reason,
                when_text,
                timeutil.now_stamp(),
                timeutil.now_stamp(),
            ),
            {"tab": tab["code"], "kind": clean_kind, "amount_cents": amount},
        )
        if clean_kind == "tip":
            store.conn.execute(
                "UPDATE dining_tabs SET tip_cents = tip_cents + ?, updated_at = ? WHERE id = ?",
                (amount, timeutil.now_stamp(), tab["id"]),
            )
        if clean_kind == "void":
            store.conn.execute(
                "UPDATE dining_tabs SET status = 'voided', void_reason = ?, "
                "closed_at = ?, updated_at = ? WHERE id = ?",
                (clean_reason, when_text, timeutil.now_stamp(), tab["id"]),
            )
        fresh = get_tab(store.conn, str(tab["code"]))
        fresh = settle_if_covered(store, actor, fresh, when_text)
    fresh["adjustment_kind"] = clean_kind
    fresh["adjustment_cents"] = amount
    return fresh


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
        tab = get_tab(store.conn, code)
        require_open_tab(tab, "take payments")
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
        fresh = get_tab(store.conn, str(tab["code"]))
        fresh = settle_if_covered(store, actor, fresh, when_text)
    fresh["payment_cents"] = amount
    fresh["payment_method"] = clean_method
    return fresh


def split_tab(conn: sqlite3.Connection, code: str, *, ways: int) -> dict[str, object]:
    """Exact-cent shares of a tab total, remainder cents first."""
    clean_ways = validation.require_int(ways, "ways", minimum=2, maximum=MAX_SPLIT_WAYS)
    tab = get_tab(conn, code)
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
