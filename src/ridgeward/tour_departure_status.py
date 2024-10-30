"""Tour departure status: confirmation, cancellation, completion.

tour_departures schedules a departure; this module moves it.
Confirmation is earned -- guide certifications valid on the
date and a manifest with a live booking -- and cancelling
settles every live booking's refund in the same transaction,
so a departure never stands cancelled over unrefunded guests."""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import members, records, timeutil, validation
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.tour_common import audit_status, require_qualified_guide
from ridgeward.tour_departures import get_departure
from ridgeward.tour_manifest import manifest
from ridgeward.vocab_tour import DEPARTURE_STATUSES, DEPARTURE_TRANSITIONS


def _confirm(store: Store, departure: dict[str, object]) -> None:
    """The earned-confirmation checks, inside the write transaction."""
    guide = members.get_member(store.conn, str(departure["guide_code"]))
    starts = timeutil.parse_stored_datetime(str(departure["starts_at"]))
    require_qualified_guide(store.conn, guide, str(departure["product_kind"]), starts)
    if departure["vehicle_code"] and departure["vehicle_status"] != "in_service":
        raise ConflictError(
            f"vehicle {departure['vehicle_code']} is {departure['vehicle_status']}, not in service",
            code="vehicle_not_in_service",
        )
    manifest_row = manifest(store.conn, records.record_id(departure))
    if manifest_row["live_bookings"] == 0:
        raise ConflictError(
            f"departure {departure['code']} has no live bookings to confirm",
            code="departure_no_bookings",
        )
    if manifest_row["unsigned_bookings"] > 0:
        raise ConflictError(
            f"departure {departure['code']} has {manifest_row['unsigned_bookings']} "
            "live booking(s) without a signed waiver",
            code="waiver_incomplete",
        )


def _cancel_with_refunds(
    store: Store, actor: str, departure: dict[str, object], reason: str
) -> int:
    """Refund every live booking in full; returns the refund total.

    Weather and operator cancellations are the house's decision,
    so no cancellation tier applies: each live booking is refunded
    its whole total with a zero fee, audited booking by booking,
    inside the caller's single write transaction.
    """
    live = store.conn.execute(
        "SELECT id, code, total_cents FROM tour_bookings "
        "WHERE departure_id = ? AND status IN ('booked', 'checked_in') ORDER BY code",
        (records.record_id(departure),),
    ).fetchall()
    stamp = timeutil.now_stamp()
    refund_total = 0
    for booking in live:
        refund = int(booking["total_cents"])
        refund_total += refund
        store.execute_audited(
            actor,
            "status",
            "tour_booking",
            int(booking["id"]),
            "UPDATE tour_bookings SET status = 'cancelled', refund_cents = ?, "
            "cancellation_fee_cents = 0, cancel_reason = ?, settled_at = ?, "
            "updated_at = ? WHERE id = ?",
            (refund, reason, stamp, stamp, booking["id"]),
            {
                "code": booking["code"],
                "from": "live",
                "to": "cancelled",
                "reason": reason,
                "refund_cents": refund,
                "departure": departure["code"],
            },
        )
    store.conn.execute(
        "UPDATE tour_departures SET refund_cents = ? WHERE id = ?",
        (refund_total, departure["id"]),
    )
    return refund_total


def set_departure_status(
    store: Store, actor: str, code: str, status: str, *, reason: str | None = None
) -> dict[str, object]:
    """Confirm, hold, resume, depart, complete, or cancel a departure.

    Holds and cancellations always state why -- the weather or the
    operator decision is the record guests argue from later -- and
    departing requires a manifest that has actually checked in.
    """
    clean_status = validation.require_choice(status, "status", DEPARTURE_STATUSES)
    clean_reason = (
        dc.require_reason(reason, f"move a departure to {clean_status}")
        if clean_status in ("weather_hold", "cancelled")
        else validation.optional_text(reason, "reason", max_length=300)
    )
    with store.write_transaction():
        departure = get_departure(store.conn, code)
        records.require_transition(DEPARTURE_TRANSITIONS, departure, clean_status, "tour departure")
        extra: dict[str, object] = {}
        if clean_status == "confirmed":
            _confirm(store, departure)
        elif clean_status == "departed":
            manifest_row = manifest(store.conn, records.record_id(departure))
            if manifest_row["checked_in_guests"] == 0 or manifest_row["booked_guests"] > 0:
                raise ConflictError(
                    f"departure {departure['code']} cannot depart with "
                    f"{manifest_row['booked_guests']} guest(s) not checked in "
                    f"and {manifest_row['checked_in_guests']} checked in",
                    code="manifest_not_checked_in",
                )
        elif clean_status == "cancelled":
            extra["refund_cents"] = _cancel_with_refunds(store, actor, departure, clean_reason)
        audit_status(
            store,
            actor,
            table="tour_departures",
            entity="tour_departure",
            record=departure,
            status=clean_status,
            reason=clean_reason,
            extra=extra,
        )
    return get_departure(store.conn, code)
