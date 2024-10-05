"""Shared lodge stay moves: room status and folio fee ringing.

Check-in and check-out each move the room and ring their fee
the same way -- an audited room status change naming the
reservation, and a folio charge only when the fee is non-zero
-- so the two flows in ``lodge_stays`` and ``lodge_checkout``
state the amounts and let this module write them.
"""

from __future__ import annotations

from ridgeward import records
from ridgeward.lodge_folio import insert_charge
from ridgeward.store import Store


def move_room(
    store: Store,
    actor: str,
    room: dict[str, object],
    status: str,
    reason: str,
    reservation: str,
) -> None:
    store.update_stamped(
        actor,
        "status",
        "lodge_room",
        records.record_id(room),
        "UPDATE lodge_rooms SET status = ?, status_reason = ?, updated_at = ? WHERE id = ?",
        (status, reason),
        {"code": room["code"], "from": room["status"], "to": status, "reservation": reservation},
    )


def ring_fee(
    store: Store,
    actor: str,
    res: dict[str, object],
    fee: int,
    *,
    kind: str,
    description: str,
) -> None:
    if fee:
        insert_charge(
            store, actor, res, kind=kind, description=description, quantity=1, unit_cents=fee
        )
