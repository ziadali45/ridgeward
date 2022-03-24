"""Rate cards: the price list invoices snapshot from.

A rate card is in force from its effective date until a newer card for
the same service supersedes it; invoices copy the rate onto each line,
so editing the price list never rewrites an issued invoice.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, vocab
from ridgeward.errors import ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_date, now_stamp, parse_date
from ridgeward.validation import (
    optional_choice,
    optional_text,
    require_choice,
    require_code,
    require_int,
)

_RATE_FIELDS = ("id", "code", "service", "unit", "rate_cents", "effective_from", "notes")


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
