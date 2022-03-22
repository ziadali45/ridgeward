"""Incident cost recovery: rate cards, invoices, and payments.

All money is exact USD cents in integers; a line amount is quantity
times the unit rate snapshotted onto the line, so editing a rate card
later never rewrites an issued invoice. Payments cannot exceed the
outstanding balance, and invoice status follows the money.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import incidents, records, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_date, now_stamp, parse_date, today_utc
from ridgeward.validation import (
    optional_choice,
    optional_int,
    optional_text,
    require_choice,
    require_code,
    require_email,
    require_int,
    require_text,
)

_RATE_FIELDS = ("id", "code", "service", "unit", "rate_cents", "effective_from", "notes")
_INVOICE_SELECT = (
    "SELECT i.*, inc.code AS incident_code FROM invoices i "
    "LEFT JOIN incidents inc ON inc.id = i.incident_id "
)
_INVOICE_FIELDS = (
    "id",
    "code",
    "incident_code",
    "payer_name",
    "payer_email",
    "status",
    "issued_on",
    "due_on",
    "notes",
)
_LINE_FIELDS = (
    "id",
    "invoice_code",
    "service",
    "description",
    "quantity",
    "unit_rate_cents",
    "amount_cents",
)
_PAYMENT_FIELDS = ("id", "invoice_code", "paid_at", "amount_cents", "method", "reference")


def get_rate_card(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, "SELECT * FROM rate_cards WHERE code = ?", code, "rate card", "rate_card_not_found"
    )
    return records.row_dict(row, _RATE_FIELDS)


def create_rate_card(
    store: Store,
    actor: str,
    *,
    code: str,
    service: str,
    unit: str,
    rate_cents: int,
    effective_from: str,
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "rate card code")
    clean_service = require_choice(service, "service", vocab.BILLABLE_SERVICES)
    clean_unit = require_choice(unit, "unit", vocab.RATE_UNITS)
    clean_rate = require_int(rate_cents, "rate_cents", minimum=0, maximum=100_000_000)
    clean_effective = format_date(parse_date(effective_from, "effective_from"))
    clean_notes = optional_text(notes, "notes")
    stamp = now_stamp()
    with store.write_transaction():
        records.ensure_code_available(
            store.conn,
            "rate_cards",
            clean_code,
            label="rate card",
            error_code="duplicate_rate_card_code",
        )
        new_id = records.insert(
            store.conn,
            "INSERT INTO rate_cards(code, service, unit, rate_cents, effective_from, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_service,
                clean_unit,
                clean_rate,
                clean_effective,
                clean_notes,
                stamp,
                stamp,
            ),
        )
        store.audit(actor, "create", "rate_card", new_id, {"code": clean_code})
    return get_rate_card(store.conn, clean_code)


def list_rate_cards(
    conn: sqlite3.Connection, *, service: str | None = None
) -> list[dict[str, object]]:
    clean_service = optional_choice(service, "service", vocab.BILLABLE_SERVICES)
    return records.list_rows(
        conn,
        "SELECT * FROM rate_cards WHERE (? IS NULL OR service = ?) "
        "ORDER BY service, effective_from DESC, code",
        (clean_service, clean_service),
        _RATE_FIELDS,
    )


def current_rate(conn: sqlite3.Connection, service: str, on_date: str) -> dict[str, object]:
    """The rate card in force for a service on a date, or a loud refusal."""
    clean_service = require_choice(service, "service", vocab.BILLABLE_SERVICES)
    clean_date = format_date(parse_date(on_date, "on_date"))
    row = conn.execute(
        "SELECT * FROM rate_cards WHERE service = ? AND effective_from <= ? "
        "ORDER BY effective_from DESC, id DESC LIMIT 1",
        (clean_service, clean_date),
    ).fetchone()
    if row is None:
        raise ValidationError(
            f"no {clean_service} rate card is in force on {clean_date}",
            code="rate_card_not_in_force",
        )
    return records.row_dict(row, _RATE_FIELDS)


def _invoice_totals(conn: sqlite3.Connection, invoice_pk: int) -> tuple[int, int]:
    row = conn.execute(
        "SELECT (SELECT COALESCE(SUM(amount_cents), 0) FROM invoice_lines "
        "WHERE invoice_id = ?) AS total, "
        "(SELECT COALESCE(SUM(amount_cents), 0) FROM invoice_payments "
        "WHERE invoice_id = ?) AS paid",
        (invoice_pk, invoice_pk),
    ).fetchone()
    return int(row["total"]), int(row["paid"])


def get_invoice(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _INVOICE_SELECT + "WHERE i.code = ?", code, "invoice", "invoice_not_found"
    )
    invoice = records.row_dict(row, _INVOICE_FIELDS)
    total, paid = _invoice_totals(conn, records.record_id(invoice))
    invoice["total_cents"] = total
    invoice["paid_cents"] = paid
    invoice["balance_cents"] = total - paid
    invoice["overdue"] = bool(
        invoice["status"] in ("issued", "partially_paid")
        and invoice["due_on"]
        and str(invoice["due_on"]) < format_date(today_utc())
    )
    return invoice


def create_invoice(
    store: Store,
    actor: str,
    *,
    code: str,
    payer_name: str,
    incident_code: str | None = None,
    payer_email: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "invoice code")
    clean_payer = require_text(payer_name, "payer_name", max_length=160)
    clean_email = require_email(payer_email, "payer_email")
    clean_notes = optional_text(notes, "notes")
    stamp = now_stamp()
    with store.write_transaction():
        incident_pk = None
        if incident_code:
            incident_pk = records.record_id(incidents.get_incident(store.conn, incident_code))
        records.ensure_code_available(
            store.conn, "invoices", clean_code, label="invoice", error_code="duplicate_invoice_code"
        )
        new_id = records.insert(
            store.conn,
            "INSERT INTO invoices(code, incident_id, payer_name, payer_email, status, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, 'draft', ?, ?, ?)",
            (clean_code, incident_pk, clean_payer, clean_email, clean_notes, stamp, stamp),
        )
        store.audit(actor, "create", "invoice", new_id, {"code": clean_code})
    return get_invoice(store.conn, clean_code)


def add_line(
    store: Store,
    actor: str,
    *,
    invoice_code: str,
    service: str,
    description: str,
    quantity: int = 1,
    unit_rate_cents: int | None = None,
    rate_card_code: str | None = None,
) -> dict[str, object]:
    clean_service = require_choice(service, "service", vocab.BILLABLE_SERVICES)
    clean_description = require_text(description, "description", max_length=300)
    clean_quantity = require_int(quantity, "quantity", minimum=1, maximum=100_000)
    clean_rate = optional_int(unit_rate_cents, "unit_rate_cents", minimum=0, maximum=100_000_000)
    if clean_rate is None and not rate_card_code:
        raise ValidationError(
            "a line needs unit_rate_cents or a rate_card_code to snapshot",
            code="line_rate_required",
        )
    with store.write_transaction():
        invoice = get_invoice(store.conn, invoice_code)
        if invoice["status"] != "draft":
            raise ConflictError(
                f"invoice {invoice['code']} is {invoice['status']}; lines only change in draft",
                code="invoice_not_draft",
            )
        if clean_rate is None:
            card = get_rate_card(store.conn, str(rate_card_code))
            if card["service"] != clean_service:
                raise ValidationError(
                    f"rate card {card['code']} prices {card['service']}, not {clean_service}",
                    code="rate_card_service_mismatch",
                )
            clean_rate = int(str(card["rate_cents"]))
        amount = clean_quantity * clean_rate
        new_id = records.insert(
            store.conn,
            "INSERT INTO invoice_lines(invoice_id, service, description, quantity, "
            "unit_rate_cents, amount_cents, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                invoice["id"],
                clean_service,
                clean_description,
                clean_quantity,
                clean_rate,
                amount,
                now_stamp(),
            ),
        )
        store.audit(
            actor,
            "invoice_line",
            "invoice",
            records.record_id(invoice),
            {"code": invoice["code"], "service": clean_service, "amount_cents": amount},
        )
    row = store.conn.execute(
        "SELECT l.*, i.code AS invoice_code FROM invoice_lines l "
        "JOIN invoices i ON i.id = l.invoice_id WHERE l.id = ?",
        (new_id,),
    ).fetchone()
    return records.row_dict(row, _LINE_FIELDS)


def list_lines(conn: sqlite3.Connection, invoice_code: str) -> list[dict[str, object]]:
    invoice = get_invoice(conn, invoice_code)
    return records.list_rows(
        conn,
        "SELECT l.*, i.code AS invoice_code FROM invoice_lines l "
        "JOIN invoices i ON i.id = l.invoice_id WHERE l.invoice_id = ? ORDER BY l.id",
        (invoice["id"],),
        _LINE_FIELDS,
    )


def issue_invoice(
    store: Store,
    actor: str,
    code: str,
    *,
    issued_on: str | None = None,
    due_days: int = 30,
) -> dict[str, object]:
    issued = parse_date(issued_on, "issued_on") if issued_on else today_utc()
    clean_due_days = require_int(due_days, "due_days", minimum=0, maximum=365)
    due = issued + timedelta(days=clean_due_days)
    with store.write_transaction():
        invoice = get_invoice(store.conn, code)
        records.require_transition(
            vocab.INVOICE_TRANSITIONS, str(invoice["status"]), "issued", "invoice", code
        )
        if int(str(invoice["total_cents"])) <= 0:
            raise ValidationError(
                f"invoice {invoice['code']} has no billable lines", code="invoice_empty"
            )
        store.conn.execute(
            "UPDATE invoices SET status = 'issued', issued_on = ?, due_on = ?, "
            "updated_at = ? WHERE id = ?",
            (format_date(issued), format_date(due), now_stamp(), invoice["id"]),
        )
        store.audit(
            actor,
            "invoice_issue",
            "invoice",
            records.record_id(invoice),
            {"code": invoice["code"], "total_cents": invoice["total_cents"]},
        )
    return get_invoice(store.conn, code)


def void_invoice(store: Store, actor: str, code: str) -> dict[str, object]:
    with store.write_transaction():
        invoice = get_invoice(store.conn, code)
        records.require_transition(
            vocab.INVOICE_TRANSITIONS, str(invoice["status"]), "void", "invoice", code
        )
        if int(str(invoice["paid_cents"])) > 0:
            raise ConflictError(
                f"invoice {invoice['code']} has payments and cannot be voided",
                code="invoice_has_payments",
            )
        store.conn.execute(
            "UPDATE invoices SET status = 'void', updated_at = ? WHERE id = ?",
            (now_stamp(), invoice["id"]),
        )
        store.audit(
            actor, "invoice_void", "invoice", records.record_id(invoice), {"code": invoice["code"]}
        )
    return get_invoice(store.conn, code)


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
        invoice = get_invoice(store.conn, invoice_code)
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


def list_invoices(
    conn: sqlite3.Connection, *, status: str | None = None, overdue_only: bool = False
) -> list[dict[str, object]]:
    clean_status = optional_choice(status, "status", vocab.INVOICE_STATUSES)
    rows = records.list_rows(
        conn,
        _INVOICE_SELECT
        + "WHERE (? IS NULL OR i.status = ?) ORDER BY i.due_on IS NULL, i.due_on, i.code",
        (clean_status, clean_status),
        _INVOICE_FIELDS,
    )
    invoices = [get_invoice(conn, str(row["code"])) for row in rows]
    if overdue_only:
        invoices = [invoice for invoice in invoices if invoice["overdue"]]
    return invoices


def billing_summary(conn: sqlite3.Connection) -> dict[str, object]:
    by_status = conn.execute(
        "SELECT status, COUNT(*) AS n FROM invoices GROUP BY status"
    ).fetchall()
    totals = conn.execute(
        "SELECT (SELECT COALESCE(SUM(amount_cents), 0) FROM invoice_lines l "
        "JOIN invoices i ON i.id = l.invoice_id WHERE i.status != 'void') AS billed, "
        "(SELECT COALESCE(SUM(amount_cents), 0) FROM invoice_payments) AS collected"
    ).fetchone()
    overdue = list_invoices(conn, overdue_only=True)
    return {
        "invoices_by_status": {row["status"]: row["n"] for row in by_status},
        "billed_cents": totals["billed"],
        "collected_cents": totals["collected"],
        "outstanding_cents": int(totals["billed"]) - int(totals["collected"]),
        "overdue_invoices": [invoice["code"] for invoice in overdue],
        "overdue_balance_cents": sum(int(str(i["balance_cents"])) for i in overdue),
    }
