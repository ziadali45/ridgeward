"""Invoice payments: exact cents against an issued balance.

A payment can never exceed the outstanding balance, and the invoice
status follows the money: issued -> partially_paid -> paid.
"""

from __future__ import annotations

from ridgeward import billing, records, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_date, now_stamp, parse_date, today_utc
from ridgeward.validation import optional_text, require_choice, require_int

_PAYMENT_FIELDS = ("id", "invoice_code", "paid_at", "amount_cents", "method", "reference")


def record_payment(
    store: Store,
    actor: str,
    *,
    invoice_code: str,
    amount_cents: int,
    method: str,
    paid_at: str | None = None,
    reference: str = "",
) -> dict[str, object]:
    clean_amount = require_int(amount_cents, "amount_cents", minimum=1, maximum=100_000_000)
    clean_method = require_choice(method, "method", vocab.PAYMENT_METHODS)
    paid = parse_date(paid_at, "paid_at") if paid_at else today_utc()
    if paid > today_utc():
        raise ValidationError("paid_at must not be in the future", code="date_in_future")
    clean_reference = optional_text(reference, "reference", max_length=120)
    with store.write_transaction():
        invoice = billing.get_invoice(store.conn, invoice_code)
        if invoice["status"] not in ("issued", "partially_paid"):
            raise ConflictError(
                f"invoice {invoice['code']} is {invoice['status']}; payments need an "
                "issued invoice",
                code="invoice_not_payable",
            )
        balance = int(str(invoice["balance_cents"]))
        if clean_amount > balance:
            raise ValidationError(
                f"payment {clean_amount} exceeds the balance {balance} cents",
                code="payment_exceeds_balance",
            )
        new_id = records.insert(
            store.conn,
            "INSERT INTO invoice_payments(invoice_id, paid_at, amount_cents, method, "
            "reference, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                invoice["id"],
                format_date(paid),
                clean_amount,
                clean_method,
                clean_reference,
                now_stamp(),
            ),
        )
        new_status = "paid" if clean_amount == balance else "partially_paid"
        store.conn.execute(
            "UPDATE invoices SET status = ?, updated_at = ? WHERE id = ?",
            (new_status, now_stamp(), invoice["id"]),
        )
        store.audit(
            actor,
            "invoice_payment",
            "invoice",
            records.record_id(invoice),
            {"code": invoice["code"], "amount_cents": clean_amount, "status": new_status},
        )
    row = store.conn.execute(
        "SELECT p.*, i.code AS invoice_code FROM invoice_payments p "
        "JOIN invoices i ON i.id = p.invoice_id WHERE p.id = ?",
        (new_id,),
    ).fetchone()
    payment = records.row_dict(row, _PAYMENT_FIELDS)
    payment["invoice_status"] = new_status
    payment["balance_cents"] = balance - clean_amount
    return payment
