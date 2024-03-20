"""Invoice lines: adding and listing exact-cent lines.

Split from ``billing``: line entry with its totals rules;
invoice creation, issuing, and voiding stay there."""

from __future__ import annotations

from ridgeward import rates, records, timeutil, validation, vocab
from ridgeward.billing import _LINE_FIELDS, get_invoice
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store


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
        new_id = store.insert_audited(
            actor,
            "invoice_line",
            "invoice",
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
            {"code": invoice["code"], "service": clean_service, "amount_cents": amount},
            entity_id=records.record_id(invoice),
        )
    row = store.conn.execute(
        "SELECT l.*, i.code AS invoice_code FROM invoice_lines l "
        "JOIN invoices i ON i.id = l.invoice_id WHERE l.id = ?",
        (new_id,),
    ).fetchone()
    return records.row_dict(row, _LINE_FIELDS)


def list_lines(conn: records.Connection, invoice_code: str) -> list[dict[str, object]]:
    invoice = get_invoice(conn, invoice_code)
    return records.list_rows(
        conn,
        "SELECT l.*, i.code AS invoice_code FROM invoice_lines l "
        "JOIN invoices i ON i.id = l.invoice_id WHERE l.invoice_id = ? ORDER BY l.id",
        (invoice["id"],),
        _LINE_FIELDS,
    )
