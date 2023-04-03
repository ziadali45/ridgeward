"""Banquet payments: deposits against the exact schedule.

A payment is money actually received against one booking --
deposit, installment, or final, by card, transfer, cash, or
cheque, on an exact date -- and the booking's paid figure is
always the sum of its payments, never asserted. A payment
never exceeds the balance still owed, so paid plus balance
always equals the total to the cent. Cancelled bookings and
settled invoices take no further money; a completed event
still takes its final payment, because settling the invoice
is earned only once the balance reaches exactly zero.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation
from ridgeward.banquet_bookings import get_booking
from ridgeward.dining_common import (
    clean_notes,
)
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.ticketing_common import num
from ridgeward.vocab_banquet import MAX_PAYMENT_CENTS, PAYMENT_KINDS, PAYMENT_METHODS

_PAYMENT_FIELDS_TEXT = "id booking_code kind method amount_cents paid_on notes"
_PAYMENT_FIELDS: tuple[str, ...] = tuple(_PAYMENT_FIELDS_TEXT.split())


def list_payments(conn: sqlite3.Connection, *, booking_code: str) -> list[dict[str, object]]:
    """Every payment on one booking, oldest first."""
    booking = get_booking(conn, booking_code)
    rows = conn.execute(
        "SELECT pay.*, b.code AS booking_code FROM banquet_payments pay "
        "JOIN banquet_bookings b ON b.id = pay.booking_id "
        "WHERE pay.booking_id = ? ORDER BY pay.paid_on, pay.id",
        (records.record_id(booking),),
    ).fetchall()
    return [records.row_dict(row, _PAYMENT_FIELDS) for row in rows]


def add_payment(
    store: Store,
    actor: str,
    *,
    booking_code: str,
    amount_cents: int,
    kind: str = "deposit",
    method: str = "card",
    paid_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    """Record money received, refusing anything past the balance."""
    amount = validation.require_int(
        amount_cents, "amount_cents", minimum=1, maximum=MAX_PAYMENT_CENTS
    )
    clean_kind = validation.require_choice(kind, "kind", PAYMENT_KINDS)
    clean_method = validation.require_choice(method, "method", PAYMENT_METHODS)
    paid_date = timeutil.parse_date(paid_on, "paid_on") if paid_on else timeutil.today_utc()
    with store.write_transaction():
        booking = get_booking(store.conn, booking_code)
        if booking["status"] == "cancelled":
            raise ConflictError(
                f"booking {booking['code']} is cancelled and takes no payments",
                code="booking_cancelled",
            )
        if booking["invoice_status"] == "settled":
            raise ConflictError(
                f"booking {booking['code']} invoice is settled and takes no payments",
                code="invoice_settled",
            )
        balance = num(booking, "balance_cents")
        if amount > balance:
            raise ConflictError(
                f"payment {amount} exceeds the {balance} cent balance on booking {booking['code']}",
                code="payment_exceeds_balance",
            )
        stamp = timeutil.now_stamp()
        payment_id = store.insert_audited(
            actor,
            "create",
            "banquet_payment",
            "INSERT INTO banquet_payments(booking_id, kind, method, amount_cents, "
            "paid_on, notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                records.record_id(booking),
                clean_kind,
                clean_method,
                amount,
                timeutil.format_date(paid_date),
                clean_notes(notes),
                stamp,
                stamp,
            ),
            {
                "booking_code": booking["code"],
                "kind": clean_kind,
                "method": clean_method,
                "amount_cents": amount,
            },
        )
    settled = get_booking(store.conn, booking_code)
    return {
        "id": payment_id,
        "booking_code": booking_code,
        "kind": clean_kind,
        "method": clean_method,
        "amount_cents": amount,
        "paid_on": timeutil.format_date(paid_date),
        "paid_cents": settled["paid_cents"],
        "balance_cents": settled["balance_cents"],
        "deposit_due_cents": settled["deposit_due_cents"],
        "deposit_paid": settled["deposit_paid"],
        "total_cents": settled["total_cents"],
    }
