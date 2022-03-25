"""Handlers for billing: rate cards, invoices, and payments."""

from __future__ import annotations

import argparse

from ridgeward import billing, payments, rates
from ridgeward.config import Settings
from ridgeward.handlers_common import Result, actor
from ridgeward.store import Store


def cmd_rate_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    card = rates.create_rate_card(
        store,
        actor(settings),
        code=args.code,
        service=args.service,
        unit=args.unit,
        rate_cents=args.rate_cents,
        effective_from=args.effective_from,
        notes=args.notes or "",
    )
    return card, 0


def cmd_rate_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return rates.list_rate_cards(store.conn, service=args.service), 0


def cmd_rate_current(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return rates.current_rate(store.conn, args.service, args.on), 0


def cmd_invoice_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    invoice = billing.create_invoice(
        store,
        actor(settings),
        code=args.code,
        payer_name=args.payer,
        incident_code=args.incident,
        payer_email=args.payer_email or "",
        notes=args.notes or "",
    )
    return invoice, 0


def cmd_invoice_show(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    invoice = billing.get_invoice(store.conn, args.code)
    invoice["lines"] = billing.list_lines(store.conn, args.code)
    return invoice, 1 if invoice["overdue"] else 0


def cmd_invoice_list(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    invoices = billing.list_invoices(store.conn, status=args.status, overdue_only=args.overdue_only)
    return invoices, 1 if any(invoice["overdue"] for invoice in invoices) else 0


def cmd_invoice_line_add(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    line = billing.add_line(
        store,
        actor(settings),
        invoice_code=args.invoice,
        service=args.service,
        description=args.description,
        quantity=args.quantity,
        unit_rate_cents=args.unit_rate_cents,
        rate_card_code=args.rate_card,
    )
    return line, 0


def cmd_invoice_issue(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    invoice = billing.issue_invoice(
        store, actor(settings), args.code, issued_on=args.issued_on, due_days=args.due_days
    )
    return invoice, 0


def cmd_invoice_void(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return billing.void_invoice(store, actor(settings), args.code), 0


def cmd_invoice_pay(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    payment = payments.record_payment(
        store,
        actor(settings),
        invoice_code=args.invoice,
        amount_cents=args.amount_cents,
        method=args.method,
        paid_at=args.paid_at,
        reference=args.reference or "",
    )
    return payment, 0


def cmd_billing_summary(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    summary = billing.billing_summary(store.conn)
    return summary, 1 if summary["overdue_invoices"] else 0
