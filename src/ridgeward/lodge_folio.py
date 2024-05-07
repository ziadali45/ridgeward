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

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError
from ridgeward.lodge_folio_totals import refresh_folio
from ridgeward.lodge_reservations import get_reservation, reservation_view
from ridgeward.store import Store
from ridgeward.vocab_lodge import (
    MANUAL_CHARGE_KINDS,
    MAX_CHARGE_QUANTITY,
    MAX_CHARGE_UNIT_CENTS,
)

_CHARGE_FIELDS = records.field_tuple(
    "id reservation_code kind description quantity unit_cents total_cents notes"
)
_PAYMENT_FIELDS = records.field_tuple(
    "id reservation_code purpose method amount_cents reference notes"
)
_CHARGEABLE = ("held", "confirmed", "checked_in")


def _folio_rows(
    conn: records.Connection,
    table: str,
    alias: str,
    fields: tuple[str, ...],
    reservation_code: str | None,
) -> list[dict[str, object]]:
    res_pk = (
        records.record_id(get_reservation(conn, reservation_code)) if reservation_code else None
    )
    rows = conn.execute(
        f"SELECT {alias}.*, v.code AS reservation_code FROM {table} {alias} "
        f"JOIN lodge_reservations v ON v.id = {alias}.reservation_id "
        f"WHERE (? IS NULL OR {alias}.reservation_id = ?) ORDER BY {alias}.id",
        (res_pk, res_pk),
    ).fetchall()
    return [records.row_dict(row, fields) for row in rows]


def list_charges(
    conn: records.Connection, *, reservation_code: str | None = None
) -> list[dict[str, object]]:
    return _folio_rows(conn, "lodge_folio_charges", "c", _CHARGE_FIELDS, reservation_code)


def list_payments(
    conn: records.Connection, *, reservation_code: str | None = None
) -> list[dict[str, object]]:
    return _folio_rows(conn, "lodge_folio_payments", "p", _PAYMENT_FIELDS, reservation_code)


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
            dc.clean_notes(notes),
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
        "notes": dc.clean_notes(notes),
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
    clean_desc = dc.clean_name(description, "description")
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
