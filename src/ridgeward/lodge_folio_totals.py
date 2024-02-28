"""Lodge folio totals and settlement refresh.

Split from lodge_common, which keeps pricing, deposit, fee,
and inventory mechanics. Folio totals state total due, paid,
balance, and refund due in exact cents for one reservation;
refresh earns the settled state only when the stay is over
and the balance is exactly zero.
"""

from __future__ import annotations

import sqlite3

from ridgeward import timeutil
from ridgeward.store import Store
from ridgeward.ticketing_common import num


def folio_totals(conn: sqlite3.Connection, reservation: dict[str, object]) -> dict[str, int]:
    """The exact-cent folio block every reservation view shares.

    Total due is the room total plus folio charges, or the
    cancellation/no-show fee plus charges once a stay has
    settled that way. Paid is the deposit held plus folio
    payments (deposit-purpose payments already live inside
    the deposit figure, so they are not counted twice).
    Balance and refund due are the two sides of paid versus
    due and are never both non-zero.
    """
    row = conn.execute(
        "SELECT (SELECT COALESCE(SUM(total_cents), 0) FROM lodge_folio_charges "
        "WHERE reservation_id = ?) AS charges_cents, "
        "(SELECT COUNT(*) FROM lodge_folio_charges WHERE reservation_id = ?) "
        "AS charges_count, "
        "(SELECT COALESCE(SUM(amount_cents), 0) FROM lodge_folio_payments "
        "WHERE reservation_id = ? AND purpose = 'folio') AS payments_cents, "
        "(SELECT COUNT(*) FROM lodge_folio_payments WHERE reservation_id = ?) "
        "AS payments_count",
        (reservation["id"], reservation["id"], reservation["id"], reservation["id"]),
    ).fetchone()
    charges = int(row["charges_cents"])
    if reservation["status"] in ("cancelled", "no_show"):
        total_due = num(reservation, "cancellation_fee_cents") + charges
    else:
        total_due = num(reservation, "room_total_cents") + charges
    paid = num(reservation, "deposit_paid_cents") + int(row["payments_cents"])
    return {
        "charges_cents": charges,
        "charges_count": int(row["charges_count"]),
        "payments_cents": int(row["payments_cents"]),
        "payments_count": int(row["payments_count"]),
        "folio_total_cents": total_due,
        "paid_cents": paid,
        "balance_cents": max(0, total_due - paid),
        "refund_due_cents": max(0, paid - total_due),
    }


def refresh_folio(store: Store, actor: str, reservation: dict[str, object]) -> str:
    """Earn or reopen the folio settled state, audited on change.

    Settled is earned, never asserted: the stay must be over
    (checked out, cancelled, or no-show) and the balance must
    be exactly zero. A charge or payment that moves the
    balance reopens or settles the folio in the same
    transaction as the line that caused it.
    """
    totals = folio_totals(store.conn, reservation)
    over = reservation["status"] in ("checked_out", "cancelled", "no_show")
    settled = "settled" if over and totals["balance_cents"] == 0 else "open"
    if settled != reservation["folio_status"]:
        store.execute_audited(
            actor,
            "update",
            "lodge_reservation",
            int(str(reservation["id"])),
            "UPDATE lodge_reservations SET folio_status = ?, updated_at = ? WHERE id = ?",
            (settled, timeutil.now_stamp(), reservation["id"]),
            {
                "code": reservation["code"],
                "folio_status": settled,
                "balance_cents": totals["balance_cents"],
            },
        )
        reservation["folio_status"] = settled
    return settled
