"""Banquet vendors: the client's contracts beside the house invoice.

Split from banquet_coordination, which keeps timeline
milestones. Vendors -- florist, photographer, videographer, DJ,
band, cake, officiant, rentals, transport, decor -- carry an
exact-cent fee and a booked/confirmed status; their fees are
summed on the booking view but never folded into its total.
"""

from __future__ import annotations

from sqlite3 import Connection

from ridgeward import dining_common as dc
from ridgeward import records, validation
from ridgeward.banquet_booking_changes import require_live_booking
from ridgeward.banquet_bookings import get_booking
from ridgeward.store import Store
from ridgeward.vocab_banquet import MAX_VENDOR_FEE_CENTS, VENDOR_KINDS, VENDOR_STATUSES

_VENDOR_FIELDS: tuple[str, ...] = records.field_tuple(
    "id booking_code kind name contact fee_cents status notes"
)


def list_vendors(conn: Connection, *, booking_code: str) -> list[dict[str, object]]:
    """Every vendor coordinated for one booking, by kind then id."""
    booking = get_booking(conn, booking_code)
    rows = conn.execute(
        "SELECT v.*, b.code AS booking_code FROM banquet_vendors v "
        "JOIN banquet_bookings b ON b.id = v.booking_id "
        "WHERE v.booking_id = ? ORDER BY v.kind, v.id",
        (records.record_id(booking),),
    ).fetchall()
    return [records.row_dict(row, _VENDOR_FIELDS) for row in rows]


def add_vendor(
    store: Store,
    actor: str,
    *,
    booking_code: str,
    kind: str,
    name: str,
    fee_cents: int,
    status: str = "booked",
    contact: str = "",
    notes: str = "",
) -> dict[str, object]:
    """Coordinate one vendor for a live booking at an exact fee."""
    clean_kind = validation.require_choice(kind, "kind", VENDOR_KINDS)
    clean_status = validation.require_choice(status, "status", VENDOR_STATUSES)
    fee = validation.require_int(fee_cents, "fee_cents", minimum=0, maximum=MAX_VENDOR_FEE_CENTS)
    with store.write_transaction():
        booking = get_booking(store.conn, booking_code)
        require_live_booking(booking, "take vendors")
        vendor_id = store.insert_stamped(
            actor,
            "create",
            "banquet_vendor",
            "INSERT INTO banquet_vendors(booking_id, kind, name, contact, "
            "fee_cents, status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                records.record_id(booking),
                clean_kind,
                dc.clean_name(name),
                validation.optional_text(contact, "contact", max_length=120),
                fee,
                clean_status,
                dc.clean_notes(notes),
            ),
            {"booking_code": booking["code"], "kind": clean_kind, "fee_cents": fee},
        )
    settled = get_booking(store.conn, booking_code)
    return {
        "id": vendor_id,
        "booking_code": booking_code,
        "kind": clean_kind,
        "name": dc.clean_name(name),
        "fee_cents": fee,
        "status": clean_status,
        "vendors_count": settled["vendors_count"],
        "vendor_fees_cents": settled["vendor_fees_cents"],
    }
