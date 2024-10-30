"""Handlers for billing: rate cards, invoices, and payments.

Declared as data through the shared handler factories; only the
invoice detail and list, which inspect overdue state per row, stay
explicit.
"""

from __future__ import annotations

from ridgeward import billing, billing_lines, billing_summary, payments, rates
from ridgeward import handlers_common as hc

cmd_rate_add = hc.write(
    rates.create_rate_card,
    fields=(
        "code service unit rate_cents effective_from",
        hc.NOTES,
    ),
)
cmd_rate_list = hc.read(rates.list_rate_cards, fields=("service",))
cmd_rate_current = hc.read(rates.current_rate, positional="service on")
cmd_invoice_add = hc.write(
    billing.create_invoice,
    fields=(
        "code",
        ("payer_name", "payer"),
        ("incident_code", "incident"),
        hc.blank("payer_email"),
        hc.NOTES,
    ),
)
cmd_invoice_line_add = hc.write(
    billing_lines.add_line,
    fields=(
        ("invoice_code", "invoice"),
        "service description quantity unit_rate_cents",
        ("rate_card_code", "rate_card"),
    ),
)
cmd_invoice_issue = hc.write(
    billing.issue_invoice, positional="code", fields=("issued_on due_days",)
)
cmd_invoice_void = hc.write(billing.void_invoice, positional="code")
cmd_invoice_pay = hc.write(
    payments.record_payment,
    fields=(
        ("invoice_code", "invoice"),
        "amount_cents method paid_at",
        hc.blank("reference"),
    ),
)
cmd_billing_summary = hc.read(
    billing_summary.billing_summary, negative=hc.key_negative("overdue_invoices")
)


cmd_invoice_show = hc.detail(
    billing.get_invoice,
    ("lines", billing_lines.list_lines, None),
    negative=hc.key_negative("overdue"),
)


cmd_invoice_list = hc.read(
    billing.list_invoices,
    fields=("status overdue_only",),
    negative=hc.rows_where("overdue"),
)
