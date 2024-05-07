"""Folio payments on a lodge reservation.

Split from lodge_folio: charge lines stay there; deposit
and folio payments, with the settle refresh, live here.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError
from ridgeward.lodge_folio_totals import refresh_folio
from ridgeward.lodge_reservations import get_reservation, reservation_view
from ridgeward.store import Store
from ridgeward.ticketing_common import num
from ridgeward.vocab_lodge import MAX_PAYMENT_CENTS, PAYMENT_METHODS


def add_payment(
    store: Store,
    actor: str,
    *,
    reservation_code: str,
    method: str,
    amount_cents: int,
    reference: str = "",
    notes: str = "",
) -> dict[str, object]:
    """Record money received; pre-arrival money is deposit money."""
    clean_method = validation.require_choice(method, "method", PAYMENT_METHODS)
    amount = validation.require_int(
        amount_cents, "amount_cents", minimum=1, maximum=MAX_PAYMENT_CENTS
    )
    clean_reference = validation.optional_text(reference, "reference", max_length=120)
    with store.write_transaction():
        res = get_reservation(store.conn, reservation_code)
        purpose = "deposit" if res["status"] in ("held", "confirmed") else "folio"
        if purpose == "deposit":
            held = num(res, "deposit_paid_cents") + amount
            if held > num(res, "room_total_cents"):
                raise ConflictError(
                    f"deposit would reach {held}, above the room total "
                    f"{res['room_total_cents']}; pay the rest as folio money in house",
                    code="deposit_exceeds_total",
                )
        stamp = timeutil.now_stamp()
        payment_pk = store.insert_audited(
            actor,
            "create",
            "lodge_folio_payment",
            "INSERT INTO lodge_folio_payments(reservation_id, purpose, method, "
            "amount_cents, reference, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                res["id"],
                purpose,
                clean_method,
                amount,
                clean_reference,
                dc.clean_notes(notes),
                stamp,
                stamp,
            ),
            {"reservation": res["code"], "purpose": purpose, "amount_cents": amount},
        )
        if purpose == "deposit":
            store.execute_audited(
                actor,
                "update",
                "lodge_reservation",
                records.record_id(res),
                "UPDATE lodge_reservations SET deposit_paid_cents = ?, updated_at = ? WHERE id = ?",
                (held, stamp, res["id"]),
                {"code": res["code"], "deposit_paid_cents": held},
            )
        refresh_folio(store, actor, get_reservation(store.conn, reservation_code))
    view = reservation_view(store.conn, reservation_code)
    return {
        "id": payment_pk,
        "reservation_code": reservation_code,
        "purpose": purpose,
        "method": clean_method,
        "amount_cents": amount,
        "reference": clean_reference,
        "deposit_paid_cents": view["deposit_paid_cents"],
        "deposit_met": view["deposit_met"],
        "paid_cents": view["paid_cents"],
        "balance_cents": view["balance_cents"],
        "refund_due_cents": view["refund_due_cents"],
        "folio_status": view["folio_status"],
        "notes": dc.clean_notes(notes),
    }
