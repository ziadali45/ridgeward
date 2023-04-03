"""Folio charges and payments on a lodge reservation.

Charges are exact-cent lines (quantity times unit price)
rung onto a live stay; early and late fees arrive through
the same line shape from check-in and check-out. Payments
before arrival are deposit money and move the deposit figure
that earns confirmation; payments during or after the stay
are folio money. The folio settles only as an earned state:
stay over and balance exactly zero, refreshed in the same
transaction as every line that moves it.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation
from ridgeward.dining_common import (
    clean_name,
    clean_notes,
)
from ridgeward.errors import ConflictError
from ridgeward.lodge_common import (
    refresh_folio,
)
from ridgeward.lodge_reservations import get_reservation, reservation_view
from ridgeward.store import Store
from ridgeward.ticketing_common import num
from ridgeward.vocab_lodge import (
    MANUAL_CHARGE_KINDS,
    MAX_CHARGE_QUANTITY,
    MAX_CHARGE_UNIT_CENTS,
    MAX_PAYMENT_CENTS,
    PAYMENT_METHODS,
)

_CHARGE_FIELDS_TEXT = "id reservation_code kind description quantity unit_cents total_cents notes"
_CHARGE_FIELDS = tuple(_CHARGE_FIELDS_TEXT.split())
_PAYMENT_FIELDS_TEXT = "id reservation_code purpose method amount_cents reference notes"
_PAYMENT_FIELDS = tuple(_PAYMENT_FIELDS_TEXT.split())
_CHARGEABLE = ("held", "confirmed", "checked_in")


def list_charges(
    conn: sqlite3.Connection, *, reservation_code: str | None = None
) -> list[dict[str, object]]:
    res_pk = (
        records.record_id(get_reservation(conn, reservation_code)) if reservation_code else None
    )
    rows = conn.execute(
        "SELECT c.*, v.code AS reservation_code FROM lodge_folio_charges c "
        "JOIN lodge_reservations v ON v.id = c.reservation_id "
        "WHERE (? IS NULL OR c.reservation_id = ?) ORDER BY c.id",
        (res_pk, res_pk),
    ).fetchall()
    return [records.row_dict(row, _CHARGE_FIELDS) for row in rows]


def list_payments(
    conn: sqlite3.Connection, *, reservation_code: str | None = None
) -> list[dict[str, object]]:
    res_pk = (
        records.record_id(get_reservation(conn, reservation_code)) if reservation_code else None
    )
    rows = conn.execute(
        "SELECT p.*, v.code AS reservation_code FROM lodge_folio_payments p "
        "JOIN lodge_reservations v ON v.id = p.reservation_id "
        "WHERE (? IS NULL OR p.reservation_id = ?) ORDER BY p.id",
        (res_pk, res_pk),
    ).fetchall()
    return [records.row_dict(row, _PAYMENT_FIELDS) for row in rows]


def insert_charge(
    store: Store,
    actor: str,
    res: dict[str, object],
    *,
    kind: str,
    description: str,
    quantity: int,
    unit_cents: int,
    notes: str = "",
) -> dict[str, object]:
    """One audited charge line inside the caller's transaction."""
    total = quantity * unit_cents
    stamp = timeutil.now_stamp()
    charge_pk = store.insert_audited(
        actor,
        "create",
        "lodge_folio_charge",
        "INSERT INTO lodge_folio_charges(reservation_id, kind, description, "
        "quantity, unit_cents, total_cents, notes, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            res["id"],
            kind,
            description,
            quantity,
            unit_cents,
            total,
            clean_notes(notes),
            stamp,
            stamp,
        ),
        {"reservation": res["code"], "kind": kind, "quantity": quantity, "total_cents": total},
    )
    return {
        "id": charge_pk,
        "reservation_code": res["code"],
        "kind": kind,
        "description": description,
        "quantity": quantity,
        "unit_cents": unit_cents,
        "total_cents": total,
        "notes": clean_notes(notes),
    }


def add_charge(
    store: Store,
    actor: str,
    *,
    reservation_code: str,
    kind: str,
    description: str,
    quantity: int = 1,
    unit_cents: int,
    notes: str = "",
) -> dict[str, object]:
    clean_kind = validation.require_choice(kind, "kind", MANUAL_CHARGE_KINDS)
    clean_qty = validation.require_int(quantity, "quantity", minimum=1, maximum=MAX_CHARGE_QUANTITY)
    clean_unit = validation.require_int(
        unit_cents, "unit_cents", minimum=0, maximum=MAX_CHARGE_UNIT_CENTS
    )
    clean_desc = clean_name(description, "description")
    with store.write_transaction():
        res = get_reservation(store.conn, reservation_code)
        if res["status"] not in _CHARGEABLE:
            raise ConflictError(
                f"reservation {res['code']} is {res['status']} and takes no charges",
                code="reservation_not_chargeable",
            )
        charge = insert_charge(
            store,
            actor,
            res,
            kind=clean_kind,
            description=clean_desc,
            quantity=clean_qty,
            unit_cents=clean_unit,
            notes=notes,
        )
        refresh_folio(store, actor, get_reservation(store.conn, reservation_code))
    view = reservation_view(store.conn, reservation_code)
    charge.update(
        {
            key: view[key]
            for key in (
                "charges_cents",
                "folio_total_cents",
                "paid_cents",
                "balance_cents",
                "folio_status",
            )
        }
    )
    return charge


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
                clean_notes(notes),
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
        "notes": clean_notes(notes),
    }
