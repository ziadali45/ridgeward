"""Parking permits: season, day, and employee, bound to one plate.

A permit names a plate, a holder, a validity window, and optionally
one lot; no lot means every lot. It is active only inside its
window and only while unrefunded, so entry scans match on the
entry date, never on the sale date. One plate may not hold two
overlapping permits that could both cover the same lot, because the
second sale would charge for access the first already grants.
Refunding returns the pro-rata share of the days after the refund
day and ends the permit for good.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.parking_common import (
    StateTransitionError,
    as_of_date,
    clean_notes,
    clean_plate,
    create_coded,
    num,
    refund_cents,
    require_reason,
)
from ridgeward.parking_lots import get_lot
from ridgeward.store import Store
from ridgeward.vocab_parking import (
    MAX_PERMIT_DAYS,
    MAX_PERMIT_PRICE_CENTS,
    PERMIT_KINDS,
    PERMIT_STATUSES,
)

_PERMIT_SELECT = (
    "SELECT p.*, l.code AS lot_code, "
    "(SELECT COUNT(*) FROM parking_entries e WHERE e.permit_id = p.id) "
    "AS entries_count, "
    "(SELECT COUNT(*) FROM parking_entries e WHERE e.permit_id = p.id "
    "AND e.status = 'inside') AS entries_inside "
    "FROM parking_permits p LEFT JOIN parking_lots l ON l.id = p.lot_id "
)
_PERMIT_FIELDS_TEXT = (
    "id code kind plate holder_name lot_code valid_from valid_until "
    "price_cents sold_on status refund_cents refunded_on refund_reason "
    "entries_count entries_inside notes"
)
_PERMIT_FIELDS: tuple[str, ...] = tuple(_PERMIT_FIELDS_TEXT.split())


def _permit_dict(row: sqlite3.Row, on: date) -> dict[str, object]:
    permit = records.row_dict(row, _PERMIT_FIELDS)
    valid_from = timeutil.parse_stored_date(str(permit["valid_from"]))
    valid_until = timeutil.parse_stored_date(str(permit["valid_until"]))
    permit["validity_days"] = (valid_until - valid_from).days + 1
    permit["is_active"] = permit["status"] == "active" and valid_from <= on <= valid_until
    permit["days_remaining"] = max(0, (valid_until - max(on, valid_from)).days + 1)
    if permit["status"] != "active" or on > valid_until:
        permit["days_remaining"] = 0
    return permit


def get_permit(
    conn: sqlite3.Connection, code: str, *, as_of: str | None = None
) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _PERMIT_SELECT + "WHERE p.code = ?", code, "parking permit", "permit_not_found"
    )
    return _permit_dict(row, as_of_date(as_of))


def _check_window(kind: str, valid_from: date, valid_until: date) -> None:
    if valid_until < valid_from:
        raise ValidationError(
            "valid_until must not be before valid_from", code="invalid_permit_window"
        )
    days = (valid_until - valid_from).days + 1
    if kind == "day" and days != 1:
        raise ValidationError(
            f"a day permit covers exactly one day, got {days}", code="invalid_permit_window"
        )
    if days > MAX_PERMIT_DAYS:
        raise ValidationError(
            f"permit validity must be at most {MAX_PERMIT_DAYS} days, got {days}",
            code="invalid_permit_window",
        )


def _overlapping_permit(
    conn: sqlite3.Connection,
    plate: str,
    lot_pk: int | None,
    valid_from: date,
    valid_until: date,
) -> sqlite3.Row | None:
    """A live permit for this plate whose window and lot coverage clash."""
    row: sqlite3.Row | None = conn.execute(
        "SELECT code FROM parking_permits WHERE plate = ? AND status = 'active' "
        "AND valid_from <= ? AND valid_until >= ? "
        "AND (lot_id IS NULL OR ? IS NULL OR lot_id = ?) ORDER BY code LIMIT 1",
        (
            plate,
            timeutil.format_date(valid_until),
            timeutil.format_date(valid_from),
            lot_pk,
            lot_pk,
        ),
    ).fetchone()
    return row


def create_permit(
    store: Store,
    actor: str,
    *,
    code: str,
    kind: str,
    plate: str,
    holder_name: str,
    valid_from: str,
    valid_until: str,
    price_cents: int,
    lot_code: str | None = None,
    sold_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "permit code")
    clean_kind = validation.require_choice(kind, "kind", PERMIT_KINDS)
    clean_plate_value = clean_plate(plate)
    holder = validation.require_text(holder_name, "holder_name", max_length=160)
    start = timeutil.parse_date(valid_from, "valid_from")
    end = timeutil.parse_date(valid_until, "valid_until")
    _check_window(clean_kind, start, end)
    price = validation.require_int(
        price_cents, "price_cents", minimum=0, maximum=MAX_PERMIT_PRICE_CENTS
    )
    sold = timeutil.parse_date(sold_on, "sold_on") if sold_on else timeutil.today_utc()
    with store.write_transaction():
        lot_pk = records.record_id(get_lot(store.conn, lot_code)) if lot_code else None
        clash = _overlapping_permit(store.conn, clean_plate_value, lot_pk, start, end)
        if clash is not None:
            raise ConflictError(
                f"plate {clean_plate_value} already holds permit {clash['code']} "
                "overlapping this window",
                code="permit_overlap",
            )
        create_coded(
            store,
            actor,
            table="parking_permits",
            entity="parking_permit",
            label="parking permit",
            duplicate_code="duplicate_permit_code",
            code=clean_code,
            sql=(
                "INSERT INTO parking_permits(code, kind, plate, holder_name, lot_id, "
                "valid_from, valid_until, price_cents, sold_on, status, notes, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)"
            ),
            values=(
                clean_code,
                clean_kind,
                clean_plate_value,
                holder,
                lot_pk,
                timeutil.format_date(start),
                timeutil.format_date(end),
                price,
                timeutil.format_date(sold),
                clean_notes(notes),
            ),
        )
    return get_permit(store.conn, clean_code, as_of=timeutil.format_date(sold))


def list_permits(
    conn: sqlite3.Connection,
    *,
    kind: str | None = None,
    status: str | None = None,
    lot_code: str | None = None,
    plate: str | None = None,
    active_only: bool = False,
    as_of: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    on = as_of_date(as_of)
    clean_kind = validation.optional_choice(kind, "kind", PERMIT_KINDS)
    clean_status = validation.optional_choice(status, "status", PERMIT_STATUSES)
    lot_pk = records.record_id(get_lot(conn, lot_code)) if lot_code else None
    clean_plate_value = clean_plate(plate) if plate else None
    permits = records.filtered_rows(
        conn,
        _PERMIT_SELECT,
        _PERMIT_FIELDS,
        (
            ("p.kind", clean_kind),
            ("p.status", clean_status),
            ("p.lot_id", lot_pk),
            ("p.plate", clean_plate_value),
        ),
        search_pattern=validation.search_pattern(search),
        search_columns=("p.code", "p.holder_name"),
        order_by="p.code",
        mapper=lambda row: _permit_dict(row, on),
    )
    if active_only:
        permits = [permit for permit in permits if permit["is_active"]]
    return permits


def refund_permit(
    store: Store,
    actor: str,
    code: str,
    *,
    refund_on: str | None = None,
    reason: str | None = None,
) -> dict[str, object]:
    """Refund the unused validity and end the permit.

    The refund day itself is spent: what returns is the pro-rata
    share of the days after it, or every cent before the window
    opens. A vehicle inside on this permit stays inside -- the
    refund ends future entries, it does not tow the car -- but its
    exit still settles under the permit it entered on.
    """
    clean_reason = require_reason(reason, "refund a permit")
    refund_day = timeutil.parse_date(refund_on, "refund_on") if refund_on else timeutil.today_utc()
    with store.write_transaction():
        permit = get_permit(store.conn, code, as_of=timeutil.format_date(refund_day))
        if permit["status"] != "active":
            raise StateTransitionError(
                f"parking permit {permit['code']} is already {permit['status']}"
            )
        valid_from = timeutil.parse_stored_date(str(permit["valid_from"]))
        valid_until = timeutil.parse_stored_date(str(permit["valid_until"]))
        if refund_day > valid_until:
            raise ConflictError(
                f"permit {permit['code']} expired {permit['valid_until']}; "
                "no validity is left to refund",
                code="permit_no_refund_value",
            )
        cents = refund_cents(num(permit, "price_cents"), valid_from, valid_until, refund_day)
        store.conn.execute(
            "UPDATE parking_permits SET status = 'refunded', refund_cents = ?, "
            "refunded_on = ?, refund_reason = ?, updated_at = ? WHERE id = ?",
            (
                cents,
                timeutil.format_date(refund_day),
                clean_reason,
                timeutil.now_stamp(),
                permit["id"],
            ),
        )
        store.audit(
            actor,
            "refund",
            "parking_permit",
            records.record_id(permit),
            {"code": permit["code"], "refund_cents": cents, "reason": clean_reason},
        )
    return get_permit(store.conn, code, as_of=timeutil.format_date(refund_day))
