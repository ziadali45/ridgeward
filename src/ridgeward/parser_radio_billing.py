"""Argument definitions for radio and billing command groups.

parser_field defines the field-operation groups; radio and
billing are the desk-side groups that share its parser home."""

from __future__ import annotations

import argparse

from ridgeward import handlers_billing, handlers_ground, vocab


def add_radio_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    radio = sub.add_parser("radio", help="radio channels, log, and checks")
    r_sub = radio.add_subparsers(dest="radio_command", required=True)

    channel_add = r_sub.add_parser("channel-add", help="add a radio channel")
    channel_add.add_argument("code")
    channel_add.add_argument("--name", required=True)
    channel_add.add_argument("--frequency", required=True)
    channel_add.add_argument("--purpose", default="patrol", choices=vocab.CHANNEL_PURPOSES)
    channel_add.add_argument("--status", default="active", choices=vocab.CHANNEL_STATUSES)
    channel_add.add_argument("--notes")
    channel_add.set_defaults(handler=handlers_ground.cmd_channel_add)

    channel_list = r_sub.add_parser("channel-list", help="list radio channels")
    channel_list.add_argument("--status", choices=vocab.CHANNEL_STATUSES)
    channel_list.add_argument("--purpose", choices=vocab.CHANNEL_PURPOSES)
    channel_list.set_defaults(handler=handlers_ground.cmd_channel_list)

    channel_status = r_sub.add_parser("channel-status", help="change a channel status")
    channel_status.add_argument("code")
    channel_status.add_argument("status", choices=vocab.CHANNEL_STATUSES)
    channel_status.set_defaults(handler=handlers_ground.cmd_channel_status)

    log_add = r_sub.add_parser("log-add", help="log a radio transmission")
    log_add.add_argument("--channel", required=True)
    log_add.add_argument("--from-call", required=True)
    log_add.add_argument("--to-call", required=True)
    log_add.add_argument("--message", required=True)
    log_add.add_argument("--kind", default="routine", choices=vocab.RADIO_LOG_KINDS)
    log_add.add_argument("--incident")
    log_add.add_argument("--at")
    log_add.set_defaults(handler=handlers_ground.cmd_radio_log_add)

    log_list = r_sub.add_parser("log-list", help="list radio traffic")
    log_list.add_argument("--channel")
    log_list.add_argument("--incident")
    log_list.add_argument("--kind", choices=vocab.RADIO_LOG_KINDS)
    log_list.add_argument("--limit", type=int, default=200)
    log_list.set_defaults(handler=handlers_ground.cmd_radio_log_list)

    check_add = r_sub.add_parser("check-add", help="record a member radio check")
    check_add.add_argument("--channel", required=True)
    check_add.add_argument("--member", required=True)
    check_add.add_argument("--result", required=True, choices=vocab.RADIO_CHECK_RESULTS)
    check_add.add_argument("--location")
    check_add.add_argument("--at")
    check_add.set_defaults(handler=handlers_ground.cmd_radio_check_add)

    check_list = r_sub.add_parser("check-list", help="list radio checks")
    check_list.add_argument("--member")
    check_list.add_argument("--result", choices=vocab.RADIO_CHECK_RESULTS)
    check_list.set_defaults(handler=handlers_ground.cmd_radio_check_list)

    summary = r_sub.add_parser("summary", help="radio traffic summary")
    summary.add_argument("--stale-hours", type=int, default=12)
    summary.set_defaults(handler=handlers_ground.cmd_radio_summary)


def add_billing_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    billing = sub.add_parser("billing", help="rate cards, invoices, and payments")
    b_sub = billing.add_subparsers(dest="billing_command", required=True)

    rate_add = b_sub.add_parser("rate-add", help="add a rate card")
    rate_add.add_argument("code")
    rate_add.add_argument("--service", required=True, choices=vocab.BILLABLE_SERVICES)
    rate_add.add_argument("--unit", required=True, choices=vocab.RATE_UNITS)
    rate_add.add_argument("--rate-cents", type=int, required=True)
    rate_add.add_argument("--effective-from", required=True)
    rate_add.add_argument("--notes")
    rate_add.set_defaults(handler=handlers_billing.cmd_rate_add)

    rate_list = b_sub.add_parser("rate-list", help="list rate cards")
    rate_list.add_argument("--service", choices=vocab.BILLABLE_SERVICES)
    rate_list.set_defaults(handler=handlers_billing.cmd_rate_list)

    rate_current = b_sub.add_parser("rate-current", help="rate in force on a date")
    rate_current.add_argument("--service", required=True, choices=vocab.BILLABLE_SERVICES)
    rate_current.add_argument("--on", required=True)
    rate_current.set_defaults(handler=handlers_billing.cmd_rate_current)

    invoice_add = b_sub.add_parser("invoice-add", help="create a draft invoice")
    invoice_add.add_argument("code")
    invoice_add.add_argument("--payer", required=True)
    invoice_add.add_argument("--incident")
    invoice_add.add_argument("--payer-email")
    invoice_add.add_argument("--notes")
    invoice_add.set_defaults(handler=handlers_billing.cmd_invoice_add)

    invoice_show = b_sub.add_parser("invoice-show", help="show an invoice with lines")
    invoice_show.add_argument("code")
    invoice_show.set_defaults(handler=handlers_billing.cmd_invoice_show)

    invoice_list = b_sub.add_parser("invoice-list", help="list invoices")
    invoice_list.add_argument("--status", choices=vocab.INVOICE_STATUSES)
    invoice_list.add_argument("--overdue-only", action="store_true")
    invoice_list.set_defaults(handler=handlers_billing.cmd_invoice_list)

    line_add = b_sub.add_parser("line-add", help="add a line to a draft invoice")
    line_add.add_argument("--invoice", required=True)
    line_add.add_argument("--service", required=True, choices=vocab.BILLABLE_SERVICES)
    line_add.add_argument("--description", required=True)
    line_add.add_argument("--quantity", type=int, default=1)
    line_add.add_argument("--unit-rate-cents", type=int)
    line_add.add_argument("--rate-card")
    line_add.set_defaults(handler=handlers_billing.cmd_invoice_line_add)

    issue = b_sub.add_parser("invoice-issue", help="issue a draft invoice")
    issue.add_argument("code")
    issue.add_argument("--issued-on")
    issue.add_argument("--due-days", type=int, default=30)
    issue.set_defaults(handler=handlers_billing.cmd_invoice_issue)

    void = b_sub.add_parser("invoice-void", help="void an unpaid invoice")
    void.add_argument("code")
    void.set_defaults(handler=handlers_billing.cmd_invoice_void)

    pay = b_sub.add_parser("invoice-pay", help="record an invoice payment")
    pay.add_argument("--invoice", required=True)
    pay.add_argument("--amount-cents", type=int, required=True)
    pay.add_argument("--method", required=True, choices=vocab.PAYMENT_METHODS)
    pay.add_argument("--paid-at")
    pay.add_argument("--reference")
    pay.set_defaults(handler=handlers_billing.cmd_invoice_pay)

    summary = b_sub.add_parser("summary", help="billing summary")
    summary.set_defaults(handler=handlers_billing.cmd_billing_summary)
