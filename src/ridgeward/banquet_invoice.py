"""Banquet final invoice: exact cents, earned settled.

The invoice is the booking's money stated whole: snapshotted
rental, per-head package money, per-head menu upgrades, the
total, what payments actually covered, and the balance. It is
``settled`` only as an earned state -- the event completed
and payments equal the total to the cent -- never by
assertion, and a settled invoice takes no further payments,
menu lines, or guest-count changes because the booking is no
longer live. Vendor fees and tasting fees ride beside the
invoice as their own exact figures, never folded in.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil
from ridgeward.banquet_bookings import get_booking
from ridgeward.banquet_common import moment, num
from ridgeward.errors import ConflictError
from ridgeward.store import Store


def invoice_view(conn: sqlite3.Connection, booking: dict[str, object]) -> dict[str, object]:
    """The final-invoice block for one booking, exact cents."""
    tasting_row = conn.execute(
        "SELECT COALESCE(SUM(fee_cents), 0) AS fees FROM banquet_tastings "
        "WHERE booking_id = ?",
        (records.record_id(booking),),
    ).fetchone()
    return {
        "booking_code": booking["code"],
        "client_name": booking["client_name"],
        "status": booking["status"],
        "invoice_status": booking["invoice_status"],
        "invoice_settled_at": booking["invoice_settled_at"],
        "guests": booking["guests"],
        "rental_cents": booking["rental_cents"],
        "per_head_cents": booking["per_head_cents"],
        "package_cents": booking["package_cents"],
        "menu_cents": booking["menu_cents"],
        "total_cents": booking["total_cents"],
        "paid_cents": booking["paid_cents"],
        "balance_cents": booking["balance_cents"],
        "vendor_fees_cents": booking["vendor_fees_cents"],
        "tasting_fees_cents": int(tasting_row["fees"]),
    }


def get_invoice(conn: sqlite3.Connection, *, booking_code: str) -> dict[str, object]:
    return invoice_view(conn, get_booking(conn, booking_code))


def settle_invoice(
    store: Store,
    actor: str,
    booking_code: str,
    *,
    at: str | None = None,
) -> dict[str, object]:
    """Settle a completed booking's invoice once paid in full.

    Both halves are earned: completing the event and paying
    the balance to exactly zero. Settling twice refuses; the
    first settled moment is the history.
    """
    settled_at = moment(at, "at")
    with store.write_transaction():
        booking = get_booking(store.conn, booking_code)
        if booking["invoice_status"] == "settled":
            raise ConflictError(
                f"booking {booking['code']} invoice already settled "
                f"at {booking['invoice_settled_at']}",
                code="invoice_already_settled",
            )
        if booking["status"] != "completed":
            raise ConflictError(
                f"booking {booking['code']} is {booking['status']}, "
                "not completed, so its invoice cannot settle",
                code="invoice_not_completed",
            )
        balance = num(booking, "balance_cents")
        if balance != 0:
            raise ConflictError(
                f"booking {booking['code']} still owes {balance} cents "
                f"of {booking['total_cents']}",
                code="invoice_balance_outstanding",
            )
        store.execute_audited(
            actor,
            "update",
            "banquet_booking",
            records.record_id(booking),
            "UPDATE banquet_bookings SET invoice_status = 'settled', "
            "invoice_settled_at = ?, updated_at = ? WHERE id = ?",
            (
                timeutil.format_datetime(settled_at),
                timeutil.now_stamp(),
                records.record_id(booking),
            ),
            {
                "code": booking["code"],
                "invoice_status": "settled",
                "total_cents": booking["total_cents"],
                "paid_cents": booking["paid_cents"],
            },
        )
    return invoice_view(store.conn, get_booking(store.conn, booking_code))
