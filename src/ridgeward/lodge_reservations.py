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

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.lodge_catalog import get_property, get_room_type, require_open_property
from ridgeward.lodge_common import (
    deposit_due_cents,
    folio_totals,
    nightly_rates,
    register,
    require_inventory,
)
from ridgeward.register_lists import window_listing
from ridgeward.store import Store
from ridgeward.ticketing_common import num
from ridgeward.vocab_lodge import MAX_NIGHTS, MAX_PARTY_SIZE, PAYMENT_METHODS, RESERVATION_STATUSES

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


def _res_dict(row: records.Row) -> dict[str, object]:
    res = records.row_dict(row, _RES_FIELDS)
    res["nightly_rates_cents"] = [int(part) for part in str(row["nightly_rates_cents"]).split(",")]
    res["deposit_shortfall_cents"] = max(
        0, num(res, "deposit_due_cents") - num(res, "deposit_paid_cents")
    )
    res["deposit_met"] = res["deposit_shortfall_cents"] == 0
    return res


get_reservation = dc.mapped_getter(
    _RES_SELECT + "WHERE v.code = ?", "lodge reservation", "reservation_not_found", _res_dict
)


def reservation_view(conn: records.Connection, code: str) -> dict[str, object]:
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
    guest = dc.clean_guest(guest_name)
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
            columns=(
                "code property_id room_type_id guest_name contact party_size check_in_on "
                "check_out_on nights base_rate_cents nightly_rates_cents "
                "first_night_cents last_night_cents room_total_cents deposit_due_cents "
                "deposit_paid_cents status notes "
            ),
            literals={"status": "held"},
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
                dc.clean_notes(notes),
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


def _folio_postprocess(
    conn: records.Connection, rows: list[dict[str, object]], _kw: dict[str, object]
) -> list[dict[str, object]]:
    for view in rows:
        view.update(folio_totals(conn, view))
    return rows


list_reservations = window_listing(
    _RES_SELECT,
    (
        (
            "property_code",
            "v.property_id",
            records.id_filter(get_property),
        ),
        (
            "room_type_code",
            "v.room_type_id",
            records.id_filter(get_room_type),
        ),
        ("status", "v.status", RESERVATION_STATUSES),
    ),
    date_column="v.check_in_on",
    order_by="v.check_in_on, v.code",
    search_columns=("v.code", "v.guest_name"),
    mapper=_res_dict,
    postprocess=_folio_postprocess,
)
