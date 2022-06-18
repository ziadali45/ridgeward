"""Handlers for billing: rate cards, invoices, and payments.

Declared as data through the shared handler factories; only the
invoice detail and list, which inspect overdue state per row, stay
explicit.
"""

from __future__ import annotations

import argparse

from ridgeward import billing, payments, rates
from ridgeward import handlers_common as hc
from ridgeward.config import Settings
from ridgeward.store import Store

cmd_rate_add = hc.write(
    rates.create_rate_card,
    fields=(
        "code service unit rate_cents effective_from",
        hc.NOTES,
    ),
)
cmd_rate_list = hc.read(rates.list_rate_cards, fields=("service",))
cmd_rate_current = hc.read(rates.current_rate, positional=("service", "on"))
cmd_invoice_add = hc.write(
    billing.create_invoice,
    fields=(
        "code",
        ("payer_name", "payer"),
        ("incident_code", "incident"),
        ("payer_email", "payer_email", hc.text_or_blank),
        hc.NOTES,
    ),
)
cmd_invoice_line_add = hc.write(
    billing.add_line,
    fields=(
        ("invoice_code", "invoice"),
        "service description quantity unit_rate_cents",
        ("rate_card_code", "rate_card"),
    ),
)
cmd_invoice_issue = hc.write(
    billing.issue_invoice, positional=("code",), fields=("issued_on", "due_days")
)
cmd_invoice_void = hc.write(billing.void_invoice, positional=("code",))
cmd_invoice_pay = hc.write(
    payments.record_payment,
    fields=(
        ("invoice_code", "invoice"),
        "amount_cents method paid_at",
        ("reference", "reference", hc.text_or_blank),
    ),
)
cmd_billing_summary = hc.read(billing.billing_summary, negative=hc.key_negative("overdue_invoices"))


def cmd_invoice_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    invoice = billing.get_invoice(store.conn, args.code)
    invoice["lines"] = billing.list_lines(store.conn, args.code)
    return invoice, 1 if invoice["overdue"] else 0


def cmd_invoice_list(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    invoices = billing.list_invoices(store.conn, status=args.status, overdue_only=args.overdue_only)
    return invoices, 1 if any(invoice["overdue"] for invoice in invoices) else 0
