"""Contractors who service systems and take work orders.

Insurance is the gate: a contractor whose cover has lapsed (or who is
not active) cannot be assigned work or record a service. The expiry
date itself is still covered; cover lapses the day after.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, timedelta

from ridgeward import facilities, records, timeutil, validation
from ridgeward import vocab_facilities as vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_PHONE_PATTERN = re.compile(r"^\+?[0-9][0-9 ()-]{5,30}$")
_FIELDS = (
    "id",
    "code",
    "name",
    "trade",
    "email",
    "phone",
    "insurance_expires_on",
    "status",
    "notes",
)


def _enrich(contractor: dict[str, object], as_of: date) -> dict[str, object]:
    expires = timeutil.parse_stored_date(str(contractor["insurance_expires_on"]))
    contractor["insurance_days_left"] = (expires - as_of).days
    contractor["insurance_expired"] = expires < as_of
    contractor["usable"] = contractor["status"] == "active" and expires >= as_of
    return contractor


def get_contractor(
    conn: sqlite3.Connection, code: str, *, as_of: str | None = None
) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, "SELECT * FROM contractors WHERE code = ?", code, "contractor", "contractor_not_found"
    )
    return _enrich(records.row_dict(row, _FIELDS), facilities.parse_day(as_of, "as_of"))


def require_usable_contractor(
    conn: sqlite3.Connection, code: str, on_date: date
) -> dict[str, object]:
    """The contractor, refused when inactive or uninsured on that date."""
    contractor = get_contractor(conn, code, as_of=timeutil.format_date(on_date))
    if contractor["status"] != "active":
        raise ConflictError(
            f"contractor {contractor['code']} is {contractor['status']}",
            code="contractor_not_active",
        )
    if contractor["insurance_expired"]:
        raise ConflictError(
            f"contractor {contractor['code']} insurance expired on "
            f"{contractor['insurance_expires_on']}",
            code="contractor_insurance_expired",
        )
    return contractor


def _clean_phone(value: str) -> str:
    phone = validation.optional_text(value, "phone", max_length=32)
    if phone and not _PHONE_PATTERN.match(phone):
        raise ValidationError(f"phone is not a valid number: {value!r}", code="invalid_phone")
    return phone


def create_contractor(
    store: Store,
    actor: str,
    code: str,
    *,
    name: str,
    trade: str,
    insurance_expires_on: str,
    email: str = "",
    phone: str = "",
    status: str = "active",
    notes: str = "",
) -> dict[str, object]:
    clean_code, clean_name = facilities.code_and_name(code, "contractor", name)
    clean_trade = validation.require_choice(trade, "trade", vocab.CONTRACTOR_TRADES)
    clean_status = validation.require_choice(status, "status", vocab.CONTRACTOR_STATUSES)
    clean_email = validation.require_email(email, "email")
    clean_phone = _clean_phone(phone)
    if not clean_email and not clean_phone:
        raise ValidationError(
            "a contractor needs an email or a phone number", code="missing_contact"
        )
    expires = timeutil.parse_date(insurance_expires_on, "insurance_expires_on")
    clean_notes, stamp = facilities.notes_and_stamp(notes)
    with store.write_transaction():
        records.ensure_code_available(
            store.conn, "contractors", clean_code, "contractor", "duplicate_contractor_code"
        )
        store.insert_audited(
            actor,
            "create",
            "contractor",
            "INSERT INTO contractors(code, name, trade, email, phone, "
            "insurance_expires_on, status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_name,
                clean_trade,
                clean_email,
                clean_phone,
                timeutil.format_date(expires),
                clean_status,
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "trade": clean_trade},
        )
    return get_contractor(store.conn, clean_code)


def list_contractors(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    trade: str | None = None,
    as_of: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clause, values = facilities.where_clause(
        (
            ("status = ?", validation.optional_choice(status, "status", vocab.CONTRACTOR_STATUSES)),
            ("trade = ?", validation.optional_choice(trade, "trade", vocab.CONTRACTOR_TRADES)),
            (
                "(code LIKE ? ESCAPE '\\' OR name LIKE ? ESCAPE '\\')",
                validation.search_pattern(search),
            ),
        )
    )
    rows = records.list_rows(
        conn, "SELECT * FROM contractors " + clause + "ORDER BY code", values, _FIELDS
    )
    when = facilities.parse_day(as_of, "as_of")
    return [_enrich(row, when) for row in rows]


def expiring_insurance(
    conn: sqlite3.Connection,
    *,
    as_of: str | None = None,
    within_days: int = vocab.DEFAULT_INSURANCE_WINDOW_DAYS,
) -> list[dict[str, object]]:
    """Active contractors expired or expiring inside the window."""
    window_days = validation.require_int(
        within_days, "within_days", minimum=0, maximum=vocab.MAX_INSURANCE_WINDOW_DAYS
    )
    when = facilities.parse_day(as_of, "as_of")
    horizon = when + timedelta(days=window_days)
    rows = records.list_rows(
        conn,
        "SELECT * FROM contractors WHERE status = 'active' AND insurance_expires_on <= ? "
        "ORDER BY insurance_expires_on, code",
        (timeutil.format_date(horizon),),
        _FIELDS,
    )
    return [_enrich(row, when) for row in rows]


def expired_insurance(
    conn: sqlite3.Connection, *, as_of: str | None = None
) -> list[dict[str, object]]:
    """Active contractors whose insurance has already lapsed."""
    when = facilities.parse_day(as_of, "as_of")
    rows = records.list_rows(
        conn,
        "SELECT * FROM contractors WHERE status = 'active' "
        "AND insurance_expires_on < ? ORDER BY insurance_expires_on, code",
        (timeutil.format_date(when),),
        _FIELDS,
    )
    return [_enrich(row, when) for row in rows]
