"""Lodge reservations: held, confirmed earned, cancelled, no-show.

Creation snapshots the nightly rates (season multipliers
applied per night), the room total, and the deposit due, so
later catalogue changes never rewrite a sold stay. A stay
starts ``held``; ``confirmed`` is earned only when the
deposit rule is met, the property is open, the room type is
active, and inventory still covers every night. Cancellation
settles on exact day tiers against the deposit held, and a
no-show keeps the first night.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation
from ridgeward.dining_common import (
    clean_guest,
    clean_notes,
    mapped_getter,
    moment,
    require_reason,
)
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.lodge_catalog import get_property, get_room_type, require_open_property
from ridgeward.lodge_common import (
    cancellation_terms,
    deposit_due_cents,
    folio_totals,
    move_status,
    nightly_rates,
    no_show_terms,
    refresh_folio,
    register,
    require_inventory,
)
from ridgeward.store import Store
from ridgeward.ticketing_common import num
from ridgeward.tour_common import window_rows
from ridgeward.vocab_lodge import (
    MAX_NIGHTS,
    MAX_PARTY_SIZE,
    PAYMENT_METHODS,
    RESERVATION_STATUSES,
    RESERVATION_TRANSITIONS,
)

_RES_SELECT = (
    "SELECT v.*, p.code AS property_code, t.code AS room_type_code, "
    "r.code AS room_code, "
    "(SELECT COUNT(*) FROM lodge_reservations n WHERE n.guest_name = v.guest_name "
    "AND n.status = 'no_show') AS guest_no_shows "
    "FROM lodge_reservations v "
    "JOIN lodge_properties p ON p.id = v.property_id "
    "JOIN lodge_room_types t ON t.id = v.room_type_id "
    "LEFT JOIN lodge_rooms r ON r.id = v.room_id "
)
_RES_FIELDS_TEXT = (
    "id code property_code room_type_code room_code guest_name contact party_size "
    "check_in_on check_out_on nights base_rate_cents first_night_cents "
    "last_night_cents room_total_cents deposit_due_cents deposit_paid_cents "
    "status status_reason cancellation_fee_cents refund_cents early_fee_cents "
    "late_fee_cents checked_in_at checked_out_at settled_at folio_status "
    "guest_no_shows notes"
)
_RES_FIELDS = tuple(_RES_FIELDS_TEXT.split())


def _res_dict(row: sqlite3.Row) -> dict[str, object]:
    res = records.row_dict(row, _RES_FIELDS)
    res["nightly_rates_cents"] = [int(part) for part in str(row["nightly_rates_cents"]).split(",")]
    res["deposit_shortfall_cents"] = max(
        0, num(res, "deposit_due_cents") - num(res, "deposit_paid_cents")
    )
    res["deposit_met"] = res["deposit_shortfall_cents"] == 0
    return res


get_reservation = mapped_getter(
    _RES_SELECT + "WHERE v.code = ?", "lodge reservation", "reservation_not_found", _res_dict
)


def reservation_view(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    """One reservation with its folio totals folded in."""
    res = get_reservation(conn, code)
    res.update(folio_totals(conn, res))
    return res


def create_reservation(
    store: Store,
    actor: str,
    *,
    code: str,
    room_type_code: str,
    guest_name: str,
    check_in_on: str,
    check_out_on: str,
    party_size: int = 1,
    deposit_cents: int = 0,
    deposit_method: str = "card",
    contact: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "reservation code")
    guest = clean_guest(guest_name)
    party = validation.require_int(party_size, "party_size", minimum=1, maximum=MAX_PARTY_SIZE)
    deposit = validation.require_int(deposit_cents, "deposit_cents", minimum=0)
    method = validation.require_choice(deposit_method, "deposit_method", PAYMENT_METHODS)
    check_in = timeutil.parse_date(check_in_on, "check_in_on")
    check_out = timeutil.parse_date(check_out_on, "check_out_on")
    nights = (check_out - check_in).days
    if nights < 1:
        raise ValidationError("check_out_on must be after check_in_on", code="invalid_interval")
    if nights > MAX_NIGHTS:
        raise ValidationError(f"a stay spans at most {MAX_NIGHTS} nights", code="stay_too_long")
    with store.write_transaction():
        room_type = get_room_type(store.conn, room_type_code)
        records.require_status(room_type, "active", "lodge room type", "room_type_not_active")
        prop = require_open_property(store.conn, str(room_type["property_code"]))
        if party > num(room_type, "capacity"):
            raise ConflictError(
                f"room type {room_type_code} holds {room_type['capacity']} guest(s), "
                f"party needs {party}",
                code="capacity_exceeded",
            )
        rates = nightly_rates(
            store.conn,
            records.record_id(room_type),
            num(room_type, "base_rate_cents"),
            check_in,
            nights,
        )
        room_total = sum(rates)
        if deposit > room_total:
            raise ValidationError(
                f"deposit_cents {deposit} exceeds the room total {room_total}",
                code="deposit_exceeds_total",
            )
        inventory = require_inventory(
            store.conn, records.record_id(room_type), room_type_code, check_in, check_out
        )
        register(
            store,
            actor,
            "reservation",
            clean_code,
            sql=(
                "INSERT INTO lodge_reservations(code, property_id, room_type_id, "
                "guest_name, contact, party_size, check_in_on, check_out_on, nights, "
                "base_rate_cents, nightly_rates_cents, first_night_cents, "
                "last_night_cents, room_total_cents, deposit_due_cents, "
                "deposit_paid_cents, status, notes, created_at, updated_at) VALUES "
                "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'held', ?, ?, ?)"
            ),
            values=(
                clean_code,
                records.record_id(prop),
                records.record_id(room_type),
                guest,
                validation.optional_text(contact, "contact", max_length=120),
                party,
                timeutil.format_date(check_in),
                timeutil.format_date(check_out),
                nights,
                num(room_type, "base_rate_cents"),
                ",".join(str(rate) for rate in rates),
                rates[0],
                rates[-1],
                room_total,
                deposit_due_cents(room_total),
                deposit,
                clean_notes(notes),
            ),
        )
        if deposit:
            res = get_reservation(store.conn, clean_code)
            stamp = timeutil.now_stamp()
            store.insert_audited(
                actor,
                "create",
                "lodge_folio_payment",
                "INSERT INTO lodge_folio_payments(reservation_id, purpose, method, "
                "amount_cents, reference, notes, created_at, updated_at) "
                "VALUES (?, 'deposit', ?, ?, '', '', ?, ?)",
                (res["id"], method, deposit, stamp, stamp),
                {"reservation": clean_code, "purpose": "deposit", "amount_cents": deposit},
            )
    view = reservation_view(store.conn, clean_code)
    view["inventory_rooms"] = inventory
    return view


def list_reservations(
    conn: sqlite3.Connection,
    *,
    property_code: str | None = None,
    room_type_code: str | None = None,
    status: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    rows = window_rows(
        conn,
        _RES_SELECT,
        equals=(
            (
                "v.property_id",
                records.record_id(get_property(conn, property_code)) if property_code else None,
            ),
            (
                "v.room_type_id",
                records.record_id(get_room_type(conn, room_type_code)) if room_type_code else None,
            ),
            ("v.status", validation.optional_choice(status, "status", RESERVATION_STATUSES)),
        ),
        date_column="v.check_in_on",
        from_on=from_on,
        to_on=to_on,
        order_by="v.check_in_on, v.code",
        search=search,
        search_columns=("v.code", "v.guest_name"),
    )
    views = []
    for row in rows:
        view = _res_dict(row)
        view.update(folio_totals(conn, view))
        views.append(view)
    return views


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
    store.execute_audited(
        actor,
        "status",
        "lodge_reservation",
        records.record_id(res),
        "UPDATE lodge_reservations SET status = ?, status_reason = ?, "
        "cancellation_fee_cents = ?, refund_cents = ?, settled_at = ?, "
        "updated_at = ? WHERE id = ?",
        (
            status,
            reason,
            terms["cancellation_fee_cents"],
            terms["refund_cents"],
            at_text,
            timeutil.now_stamp(),
            res["id"],
        ),
        {
            "code": res["code"],
            "from": res["status"],
            "to": status,
            "reason": reason,
            "cancellation_fee_cents": terms["cancellation_fee_cents"],
            "refund_cents": terms["refund_cents"],
            "balance_due_cents": terms["balance_due_cents"],
        },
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
    clean_reason = (
        require_reason(reason, "cancel a reservation")
        if clean_status == "cancelled"
        else validation.optional_text(reason, "reason", max_length=300)
    )
    settled_at = moment(at, "at")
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
