"""Event updates and capacity status sync.

Split from ``event_register``: updating an event and keeping
its capacity status honest; creation stays there."""

from __future__ import annotations

from ridgeward import (
    records,
    timeutil,
    validation,
)
from ridgeward import ticketing_common as tc
from ridgeward import vocab_events as vocab
from ridgeward.errors import ConflictError
from ridgeward.event_register import get_event
from ridgeward.store import Store


def _audit_status(
    store: Store, actor: str, event: dict[str, object], to: str, **extra: object
) -> None:
    store.audit(
        actor,
        "status",
        "event",
        records.record_id(event),
        {"code": event["code"], "from": event["status"], "to": to, **extra},
    )


def sync_capacity_status(store: Store, actor: str, event: dict[str, object]) -> str:
    """Earn or hand back ``full`` from the confirmed-entry count.

    Runs inside the caller's transaction after any change to who
    holds a spot, so the status and the entries move together.
    """
    status = str(event["status"])
    if status not in ("open", "full"):
        return status
    fresh = get_event(store.conn, str(event["code"]))
    confirmed = tc.num(fresh, "confirmed_entries")
    capacity = tc.num(fresh, "capacity")
    earned = "full" if confirmed >= capacity else "open"
    if earned != status:
        store.conn.execute(
            "UPDATE events SET status = ?, updated_at = ? WHERE id = ?",
            (earned, timeutil.now_stamp(), event["id"]),
        )
        _audit_status(store, actor, event, earned, earned="capacity")
    return earned


def update_event(
    store: Store,
    actor: str,
    code: str,
    *,
    name: str | None = None,
    entry_fee_cents: int | None = None,
    capacity: int | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Correct an event; the fee locks once entries can be sold."""
    updates = validation.collect_updates(
        ("name", name, validation.text("name")),
        (
            "entry_fee_cents",
            entry_fee_cents,
            validation.bounded("entry_fee_cents", vocab.MAX_ENTRY_FEE_CENTS),
        ),
        ("capacity", capacity, validation.bounded("capacity", vocab.MAX_CAPACITY, 1)),
        ("notes", notes, validation.optional("notes")),
    )
    with store.write_transaction():
        event = get_event(store.conn, code)
        status = str(event["status"])
        if status in ("completed", "cancelled"):
            raise ConflictError(
                f"event {event['code']} is {status} and cannot be corrected",
                code="event_terminal",
            )
        if "entry_fee_cents" in updates and status != "draft":
            raise ConflictError(
                "the entry fee locks once the event leaves draft; "
                "entries already sold keep their price",
                code="fee_locked",
            )
        if "capacity" in updates:
            if status == "running":
                raise ConflictError(
                    "capacity cannot change while the event is running",
                    code="capacity_locked",
                )
            confirmed = tc.num(event, "confirmed_entries")
            if int(str(updates["capacity"])) < confirmed:
                raise ConflictError(
                    f"capacity {updates['capacity']} is below the {confirmed} "
                    "confirmed entries already holding spots",
                    code="capacity_below_entries",
                )
        records.apply_updates(
            store, actor, table="events", entity="event", record=event, updates=updates
        )
        sync_capacity_status(store, actor, get_event(store.conn, code))
    return get_event(store.conn, code)
