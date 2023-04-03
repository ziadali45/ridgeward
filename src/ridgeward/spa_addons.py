"""Retail add-ons on a spa booking.

An add-on is one retail, refreshment, rental, or other line
rung onto a live booking: a named item, an exact quantity, and
an exact-cent unit price snapshotted onto the line. The line
total is quantity times unit price, and the booking's
``addons_cents`` and ``total_cents`` move by exactly that
amount in the same write transaction, so a package guest who
owed nothing for the treatment owes precisely the add-ons, and
a later cancellation tier applies to the whole total the guest
actually paid. Settled bookings take no add-ons.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation
from ridgeward.dining_common import (
    clean_name,
    clean_notes,
)
from ridgeward.errors import ConflictError
from ridgeward.spa_bookings import get_booking
from ridgeward.store import Store
from ridgeward.ticketing_common import num
from ridgeward.vocab_spa import (
    ADDON_KINDS,
    BOOKING_LIVE_STATUSES,
    MAX_ADDON_PRICE_CENTS,
    MAX_ADDON_QUANTITY,
)

_ADDON_FIELDS_TEXT = "id booking_code name kind quantity unit_price_cents total_cents notes"
_ADDON_FIELDS: tuple[str, ...] = tuple(_ADDON_FIELDS_TEXT.split())


def list_addons(
    conn: sqlite3.Connection, *, booking_code: str | None = None
) -> list[dict[str, object]]:
    """Add-on lines, optionally for one booking, oldest first."""
    booking_pk = records.record_id(get_booking(conn, booking_code)) if booking_code else None
    rows = conn.execute(
        "SELECT a.*, b.code AS booking_code FROM spa_booking_addons a "
        "JOIN spa_bookings b ON b.id = a.booking_id "
        "WHERE (? IS NULL OR a.booking_id = ?) ORDER BY a.id",
        (booking_pk, booking_pk),
    ).fetchall()
    return [records.row_dict(row, _ADDON_FIELDS) for row in rows]


def add_addon(
    store: Store,
    actor: str,
    *,
    booking_code: str,
    name: str,
    kind: str = "retail",
    quantity: int = 1,
    unit_price_cents: int,
    notes: str = "",
) -> dict[str, object]:
    clean_name_value = clean_name(name)
    clean_kind = validation.require_choice(kind, "kind", ADDON_KINDS)
    clean_quantity = validation.require_int(
        quantity, "quantity", minimum=1, maximum=MAX_ADDON_QUANTITY
    )
    unit_price = validation.require_int(
        unit_price_cents, "unit_price_cents", minimum=0, maximum=MAX_ADDON_PRICE_CENTS
    )
    line_total = clean_quantity * unit_price
    with store.write_transaction():
        booking = get_booking(store.conn, booking_code)
        if booking["status"] not in BOOKING_LIVE_STATUSES:
            raise ConflictError(
                f"booking {booking['code']} is {booking['status']} and takes no add-ons",
                code="booking_not_live",
            )
        stamp = timeutil.now_stamp()
        addon_pk = records.insert(
            store.conn,
            "INSERT INTO spa_booking_addons(booking_id, name, kind, quantity, "
            "unit_price_cents, total_cents, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                records.record_id(booking),
                clean_name_value,
                clean_kind,
                clean_quantity,
                unit_price,
                line_total,
                clean_notes(notes),
                stamp,
                stamp,
            ),
        )
        addons_cents = num(booking, "addons_cents") + line_total
        total_cents = num(booking, "total_cents") + line_total
        store.execute_audited(
            actor,
            "create",
            "spa_booking_addon",
            addon_pk,
            "UPDATE spa_bookings SET addons_cents = ?, total_cents = ?, "
            "updated_at = ? WHERE id = ?",
            (addons_cents, total_cents, stamp, booking["id"]),
            {
                "booking": booking["code"],
                "name": clean_name_value,
                "kind": clean_kind,
                "quantity": clean_quantity,
                "total_cents": line_total,
            },
        )
        store.audit(
            actor,
            "update",
            "spa_booking",
            records.record_id(booking),
            {
                "code": booking["code"],
                "fields": ["addons_cents", "total_cents"],
                "addons_cents": addons_cents,
                "total_cents": total_cents,
            },
        )
    return {
        "id": addon_pk,
        "booking_code": booking["code"],
        "name": clean_name_value,
        "kind": clean_kind,
        "quantity": clean_quantity,
        "unit_price_cents": unit_price,
        "total_cents": line_total,
        "booking_addons_cents": addons_cents,
        "booking_total_cents": total_cents,
        "notes": clean_notes(notes),
    }
