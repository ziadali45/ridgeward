"""Incident cost recovery: invoices and payments.

All money is exact USD cents in integers; a line amount is quantity
times the unit rate snapshotted onto the line, so editing a rate card
later never rewrites an issued invoice. Payments cannot exceed the
outstanding balance, and invoice status follows the money.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import incidents, rates, records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_INVOICE_SELECT = (
    "SELECT i.*, inc.code AS incident_code FROM invoices i "
    "LEFT JOIN incidents inc ON inc.id = i.incident_id "
)
_INVOICE_FIELDS_TEXT = (
    "id code incident_code payer_name payer_email status issued_on due_on "
    "notes"
)
_INVOICE_FIELDS: tuple[str, ...] = tuple(_INVOICE_FIELDS_TEXT.split())
_LINE_FIELDS_TEXT = (
    "id invoice_code service description quantity unit_rate_cents "
    "amount_cents"
)
_LINE_FIELDS: tuple[str, ...] = tuple(_LINE_FIELDS_TEXT.split())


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
    return _finish_invoice(invoice, total, paid)


def _finish_invoice(invoice: dict[str, object], total: int, paid: int) -> dict[str, object]:
    """Derive balance and overdue from totals, wherever they came from."""
    invoice["total_cents"] = total
    invoice["paid_cents"] = paid
    invoice["balance_cents"] = total - paid
    invoice["overdue"] = bool(
        invoice["status"] in ("issued", "partially_paid")
        and invoice["due_on"]
        and str(invoice["due_on"]) < timeutil.format_date(timeutil.today_utc())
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
    clean_code = validation.require_code(code, "invoice code")
    clean_payer = validation.require_text(payer_name, "payer_name", max_length=160)
    clean_email = validation.require_email(payer_email, "payer_email")
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        incident_pk = None
        if incident_code:
            incident_pk = records.record_id(incidents.get_incident(store.conn, incident_code))
        records.ensure_code_available(
            store.conn, "invoices", clean_code, label="invoice", error_code="duplicate_invoice_code"
        )
        store.insert_audited(
            actor,
            "create",
            "invoice",
            "INSERT INTO invoices(code, incident_id, payer_name, payer_email, status, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, 'draft', ?, ?, ?)",
            (clean_code, incident_pk, clean_payer, clean_email, clean_notes, stamp, stamp),
            {"code": clean_code},
        )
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
    clean_service = validation.require_choice(service, "service", vocab.BILLABLE_SERVICES)
    clean_description = validation.require_text(description, "description", max_length=300)
    clean_quantity = validation.require_int(quantity, "quantity", minimum=1, maximum=100_000)
    clean_rate = validation.optional_int(
        unit_rate_cents, "unit_rate_cents", minimum=0, maximum=100_000_000
    )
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
            card = rates.get_rate_card(store.conn, str(rate_card_code))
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
                timeutil.now_stamp(),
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
    issued = timeutil.parse_date(issued_on, "issued_on") if issued_on else timeutil.today_utc()
    clean_due_days = validation.require_int(due_days, "due_days", minimum=0, maximum=365)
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
            (
                timeutil.format_date(issued),
                timeutil.format_date(due),
                timeutil.now_stamp(),
                invoice["id"],
            ),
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
            (timeutil.now_stamp(), invoice["id"]),
        )
        store.audit(
            actor, "invoice_void", "invoice", records.record_id(invoice), {"code": invoice["code"]}
        )
    return get_invoice(store.conn, code)


def list_invoices(
    conn: sqlite3.Connection, *, status: str | None = None, overdue_only: bool = False
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.INVOICE_STATUSES)
    # One set-based query: line and payment totals are grouped joins, so
    # listing never re-fetches each invoice or re-runs its aggregates.
    rows = conn.execute(
        "SELECT i.*, inc.code AS incident_code, "
        "COALESCE(t.total, 0) AS total_cents, COALESCE(p.paid, 0) AS paid_cents "
        "FROM invoices i LEFT JOIN incidents inc ON inc.id = i.incident_id "
        "LEFT JOIN (SELECT invoice_id, SUM(amount_cents) AS total FROM invoice_lines "
        "GROUP BY invoice_id) t ON t.invoice_id = i.id "
        "LEFT JOIN (SELECT invoice_id, SUM(amount_cents) AS paid FROM invoice_payments "
        "GROUP BY invoice_id) p ON p.invoice_id = i.id "
        "WHERE (? IS NULL OR i.status = ?) ORDER BY i.due_on IS NULL, i.due_on, i.code",
        (clean_status, clean_status),
    ).fetchall()
    invoices = [
        _finish_invoice(
            records.row_dict(row, _INVOICE_FIELDS),
            int(row["total_cents"]),
            int(row["paid_cents"]),
        )
        for row in rows
    ]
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
