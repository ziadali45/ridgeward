"""Lodge reservation status settlement.

lodge_reservations creates the reservation; this module
moves it through confirm, check-in, and settle, folio
included."""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import dining_status, records, timeutil, tour_common, validation
from ridgeward.errors import ConflictError
from ridgeward.lodge_catalog import get_room_type, require_open_property
from ridgeward.lodge_common import move_status, require_inventory
from ridgeward.lodge_fees import cancellation_terms, no_show_terms
from ridgeward.lodge_folio_totals import refresh_folio
from ridgeward.lodge_reservations import get_reservation, reservation_view
from ridgeward.store import Store
from ridgeward.ticketing_common import num
from ridgeward.vocab_lodge import RESERVATION_STATUSES, RESERVATION_TRANSITIONS


def _confirm(store: Store, res: dict[str, object]) -> None:
    """The earned-confirmation checks, inside the write transaction."""
    if not res["deposit_met"]:
        raise ConflictError(
            f"reservation {res['code']} deposit {res['deposit_paid_cents']} is below "
            f"the {res['deposit_due_cents']} due; shortfall "
            f"{res['deposit_shortfall_cents']} cents",
            code="deposit_not_met",
        )
    room_type = get_room_type(store.conn, str(res["room_type_code"]))
    records.require_status(room_type, "active", "lodge room type", "room_type_not_active")
    require_open_property(store.conn, str(res["property_code"]))
    if num(res, "party_size") > num(room_type, "capacity"):
        raise ConflictError(
            f"room type {res['room_type_code']} now holds {room_type['capacity']} "
            f"guest(s), party needs {res['party_size']}",
            code="capacity_exceeded",
        )
    require_inventory(
        store.conn,
        records.record_id(room_type),
        str(res["room_type_code"]),
        timeutil.parse_stored_date(str(res["check_in_on"])),
        timeutil.parse_stored_date(str(res["check_out_on"])),
        exclude_pk=records.record_id(res),
    )


def _settle(
    store: Store,
    actor: str,
    res: dict[str, object],
    status: str,
    terms: dict[str, int],
    reason: str,
    at_text: str,
) -> None:
    """Settle a cancelled or no-show stay, audited with its money."""
    tour_common.settle_status(
        store,
        actor,
        table="lodge_reservations",
        entity="lodge_reservation",
        record=res,
        status=status,
        reason=reason,
        terms=terms,
        at_text=at_text,
        extra_detail={"balance_due_cents": terms["balance_due_cents"]},
    )


def set_reservation_status(
    store: Store,
    actor: str,
    code: str,
    status: str,
    *,
    at: str | None = None,
    reason: str | None = None,
) -> dict[str, object]:
    """Confirm earned, cancel on tier, or record a no-show.

    Cancellation always states why and settles on the exact
    day tier; a no-show settles only from ``confirmed`` and
    only once the check-in date has arrived, so a merely held
    guest is never charged the first night.
    """
    clean_status = validation.require_choice(status, "status", RESERVATION_STATUSES)
    if clean_status in ("held", "checked_in", "checked_out"):
        raise ConflictError(
            f"reservation status {clean_status} is not set directly; "
            "check-in and check-out have their own commands",
            code="invalid_state_transition",
        )
    _, clean_reason = dining_status.status_reason(
        clean_status,
        RESERVATION_STATUSES,
        reason,
        required_for=("cancelled",),
        action="cancel a reservation",
    )
    settled_at = dc.moment(at, "at")
    terms: dict[str, int] = {}
    with store.write_transaction():
        res = get_reservation(store.conn, code)
        records.require_transition(RESERVATION_TRANSITIONS, res, clean_status, "lodge reservation")
        if clean_status == "confirmed":
            _confirm(store, res)
            move_status(store, actor, "reservation", res, "confirmed", clean_reason)
        elif clean_status == "cancelled":
            check_in = timeutil.parse_stored_date(str(res["check_in_on"]))
            if settled_at.date() >= check_in:
                raise ConflictError(
                    f"reservation {res['code']} cannot cancel on or after the "
                    f"{res['check_in_on']} check-in date",
                    code="cancellation_after_checkin",
                )
            terms = cancellation_terms(
                num(res, "room_total_cents"),
                num(res, "deposit_paid_cents"),
                check_in,
                settled_at,
            )
            _settle(
                store,
                actor,
                res,
                "cancelled",
                terms,
                clean_reason,
                timeutil.format_datetime(settled_at),
            )
        else:  # no_show
            if settled_at.date() < timeutil.parse_stored_date(str(res["check_in_on"])):
                raise ConflictError(
                    f"reservation {res['code']} checks in {res['check_in_on']}; "
                    "a no-show cannot settle before that date",
                    code="no_show_before_checkin",
                )
            terms = no_show_terms(num(res, "first_night_cents"), num(res, "deposit_paid_cents"))
            _settle(
                store,
                actor,
                res,
                "no_show",
                terms,
                clean_reason,
                timeutil.format_datetime(settled_at),
            )
        settled = get_reservation(store.conn, code)
        refresh_folio(store, actor, settled)
    view = reservation_view(store.conn, code)
    view.update(terms)
    return view
