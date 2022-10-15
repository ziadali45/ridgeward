"""Tour bookings: a party on a departure manifest.

Booking snapshots the product's per-guest price and applies the
group discount by party size, so the total is exact cents from the
moment of sale. The party attests an ability level at or above
the product's requirement and a youngest age at or above its
minimum; both attestations are recorded, not just checked. A
waiver may be signed at booking or later, but check-in requires
it, confirmation requires it of every live booking, and a booking
added to an already-confirmed departure must arrive signed.

Guest cancellation settles on exact tiers by whole hours before
the start -- free at 72, a quarter kept from 24, half inside the
last day -- with fee plus refund always equalling the total. A
no-show keeps the whole total. Capacity is derived from live
guests against the departure's snapshotted capacity, so a party
that would overfill the tour is refused with the seats left.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation
from ridgeward.dining_common import mapped_getter
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.tour_common import (
    booking_money,
    cancellation_terms,
    clean_guest,
    clean_notes,
    create_coded,
    discount_pct,
    list_params,
    manifest,
    moment,
    num,
    require_reason,
)
from ridgeward.tour_departures import get_departure
from ridgeward.tour_products import get_product
from ridgeward.vocab_tour import (
    ABILITY_LEVELS,
    ABILITY_RANK,
    BOOKING_STATUSES,
    MAX_PARTY_SIZE,
    MAX_YOUNGEST_AGE,
)

_BOOKING_SELECT = (
    "SELECT b.*, d.code AS departure_code, d.starts_at AS departure_starts_at, "
    "d.status AS departure_status, d.capacity AS departure_capacity, "
    "p.code AS product_code, p.kind AS product_kind, "
    "(SELECT COUNT(*) FROM tour_bookings n WHERE n.guest_name = b.guest_name "
    "AND n.status = 'no_show') AS guest_no_shows, "
    "(SELECT COALESCE(e.beacon_issued + e.shovel_issued + e.probe_issued "
    "- e.beacon_returned - e.shovel_returned - e.probe_returned "
    "- e.beacon_lost - e.shovel_lost - e.probe_lost, 0) "
    "FROM tour_equipment_issues e WHERE e.booking_id = b.id) "
    "AS equipment_outstanding, "
    "(SELECT COALESCE(e.loss_fee_cents, 0) FROM tour_equipment_issues e "
    "WHERE e.booking_id = b.id) AS loss_fee_cents "
    "FROM tour_bookings b "
    "JOIN tour_departures d ON d.id = b.departure_id "
    "JOIN tour_products p ON p.id = d.product_id "
)
_BOOKING_FIELDS_TEXT = (
    "id code departure_code departure_starts_at departure_status "
    "departure_capacity product_code product_kind guest_name party_size "
    "ability_level youngest_age waiver_signed waiver_signed_at status "
    "unit_price_cents gross_cents discount_cents total_cents "
    "cancellation_fee_cents refund_cents contact cancel_reason "
    "checked_in_at settled_at guest_no_shows equipment_outstanding "
    "loss_fee_cents notes"
)
_BOOKING_FIELDS: tuple[str, ...] = tuple(_BOOKING_FIELDS_TEXT.split())


def _booking_dict(row: sqlite3.Row) -> dict[str, object]:
    booking = records.row_dict(row, _BOOKING_FIELDS)
    booking["waiver_signed"] = bool(booking["waiver_signed"])
    booking["discount_pct"] = discount_pct(num(booking, "party_size"))
    booking["net_cents"] = num(booking, "total_cents") - num(booking, "refund_cents")
    return booking


get_booking = mapped_getter(
    _BOOKING_SELECT + "WHERE b.code = ?", "tour booking", "booking_not_found", _booking_dict
)


def create_booking(
    store: Store,
    actor: str,
    *,
    code: str,
    departure_code: str,
    guest_name: str,
    party_size: int,
    ability_level: str,
    youngest_age: int,
    waiver_signed: bool = False,
    contact: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "booking code")
    guest = clean_guest(guest_name)
    party = validation.require_int(party_size, "party_size", minimum=1, maximum=MAX_PARTY_SIZE)
    ability = validation.require_choice(ability_level, "ability_level", ABILITY_LEVELS)
    youngest = validation.require_int(
        youngest_age, "youngest_age", minimum=0, maximum=MAX_YOUNGEST_AGE
    )
    with store.write_transaction():
        departure = get_departure(store.conn, departure_code)
        if departure["status"] not in ("scheduled", "confirmed"):
            raise ConflictError(
                f"departure {departure['code']} is {departure['status']} and takes no bookings",
                code="departure_not_bookable",
            )
        product = get_product(store.conn, str(departure["product_code"]))
        if ABILITY_RANK[ability] < ABILITY_RANK[str(product["ability_level"])]:
            raise ConflictError(
                f"party ability {ability} is below the {product['ability_level']} "
                f"required for {product['code']}",
                code="ability_below_required",
            )
        if youngest < num(product, "min_age"):
            raise ConflictError(
                f"youngest guest age {youngest} is below the minimum "
                f"{product['min_age']} for {product['code']}",
                code="below_min_age",
            )
        if departure["status"] == "confirmed" and not waiver_signed:
            raise ConflictError(
                f"departure {departure['code']} is confirmed; a new booking "
                "must arrive with a signed waiver",
                code="waiver_required",
            )
        live = manifest(store.conn, records.record_id(departure))["live_guests"]
        capacity = num(departure, "capacity")
        if live + party > capacity:
            raise ConflictError(
                f"departure {departure['code']} has {capacity - live} seat(s) left, "
                f"party needs {party}",
                code="capacity_exceeded",
            )
        unit_price = num(product, "price_cents")
        money = booking_money(unit_price, party)
        create_coded(
            store,
            actor,
            table="tour_bookings",
            entity="tour_booking",
            label="tour booking",
            duplicate_code="duplicate_booking_code",
            code=clean_code,
            sql=(
                "INSERT INTO tour_bookings(code, departure_id, guest_name, party_size, "
                "ability_level, youngest_age, waiver_signed, waiver_signed_at, status, "
                "unit_price_cents, gross_cents, discount_cents, total_cents, contact, "
                "notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'booked', ?, ?, ?, ?, ?, ?, ?, ?)"
            ),
            values=(
                clean_code,
                records.record_id(departure),
                guest,
                party,
                ability,
                youngest,
                1 if waiver_signed else 0,
                timeutil.now_stamp() if waiver_signed else None,
                unit_price,
                money["gross_cents"],
                money["discount_cents"],
                money["total_cents"],
                validation.optional_text(contact, "contact", max_length=120),
                clean_notes(notes),
            ),
        )
    return get_booking(store.conn, clean_code)


def list_bookings(
    conn: sqlite3.Connection,
    *,
    departure_code: str | None = None,
    status: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", BOOKING_STATUSES)
    departure_pk = (
        records.record_id(get_departure(conn, departure_code)) if departure_code else None
    )
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _BOOKING_SELECT + "WHERE (? IS NULL OR b.departure_id = ?) AND (? IS NULL OR b.status = ?) "
        "AND (? IS NULL OR date(d.starts_at) >= ?) "
        "AND (? IS NULL OR date(d.starts_at) <= ?) "
        "AND (? IS NULL OR b.code LIKE ? ESCAPE '\\' "
        "OR b.guest_name LIKE ? ESCAPE '\\') "
        "ORDER BY d.starts_at, b.code",
        list_params((departure_pk, clean_status), from_on, to_on, pattern, pattern_slots=2),
    ).fetchall()
    return [_booking_dict(row) for row in rows]


def _require_booked(booking: dict[str, object], action: str) -> None:
    if booking["status"] != "booked":
        raise ConflictError(
            f"booking {booking['code']} is {booking['status']} and cannot {action}",
            code="booking_not_booked",
        )


def _settle(
    store: Store,
    actor: str,
    booking: dict[str, object],
    *,
    status: str,
    fee_cents: int,
    refund_cents: int,
    reason: str,
    at_text: str,
) -> None:
    """Settle a booking cancelled or no-show, audited with its money."""
    store.conn.execute(
        "UPDATE tour_bookings SET status = ?, cancellation_fee_cents = ?, "
        "refund_cents = ?, cancel_reason = ?, settled_at = ?, updated_at = ? "
        "WHERE id = ?",
        (status, fee_cents, refund_cents, reason, at_text, timeutil.now_stamp(), booking["id"]),
    )
    store.audit(
        actor,
        "status",
        "tour_booking",
        records.record_id(booking),
        {
            "code": booking["code"],
            "from": booking["status"],
            "to": status,
            "reason": reason,
            "cancellation_fee_cents": fee_cents,
            "refund_cents": refund_cents,
        },
    )


def cancel_booking(
    store: Store,
    actor: str,
    code: str,
    *,
    reason: str | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Cancel a booked party on the exact tier for its notice."""
    clean_reason = require_reason(reason, "cancel a booking")
    cancelled_at = moment(at, "at")
    with store.write_transaction():
        booking = get_booking(store.conn, code)
        _require_booked(booking, "cancel")
        starts = timeutil.parse_stored_datetime(str(booking["departure_starts_at"]))
        if cancelled_at >= starts:
            raise ConflictError(
                f"booking {booking['code']} cannot cancel at or after the "
                f"{booking['departure_starts_at']} departure start",
                code="cancellation_after_start",
            )
        terms = cancellation_terms(num(booking, "total_cents"), starts, cancelled_at)
        _settle(
            store,
            actor,
            booking,
            status="cancelled",
            fee_cents=terms["cancellation_fee_cents"],
            refund_cents=terms["refund_cents"],
            reason=clean_reason,
            at_text=timeutil.format_datetime(cancelled_at),
        )
    settled = get_booking(store.conn, code)
    settled.update(terms)
    return settled


def sign_waiver(store: Store, actor: str, code: str, *, at: str | None = None) -> dict[str, object]:
    """Record the party's signed waiver before check-in."""
    signed_at = moment(at, "at")
    with store.write_transaction():
        booking = get_booking(store.conn, code)
        _require_booked(booking, "sign a waiver")
        if booking["waiver_signed"]:
            raise ValidationError(
                f"booking {booking['code']} already has a signed waiver", code="no_changes"
            )
        store.conn.execute(
            "UPDATE tour_bookings SET waiver_signed = 1, waiver_signed_at = ?, "
            "updated_at = ? WHERE id = ?",
            (timeutil.format_datetime(signed_at), timeutil.now_stamp(), booking["id"]),
        )
        store.audit(
            actor,
            "update",
            "tour_booking",
            records.record_id(booking),
            {"code": booking["code"], "fields": ["waiver_signed"]},
        )
    return get_booking(store.conn, code)


def check_in_booking(
    store: Store, actor: str, code: str, *, at: str | None = None
) -> dict[str, object]:
    """Check a party in: signed waiver, confirmed departure."""
    checked_at = moment(at, "at")
    with store.write_transaction():
        booking = get_booking(store.conn, code)
        _require_booked(booking, "check in")
        if not booking["waiver_signed"]:
            raise ConflictError(
                f"booking {booking['code']} has no signed waiver and cannot check in",
                code="waiver_required",
            )
        if booking["departure_status"] != "confirmed":
            raise ConflictError(
                f"departure {booking['departure_code']} is "
                f"{booking['departure_status']}, not confirmed",
                code="departure_not_confirmed",
            )
        store.conn.execute(
            "UPDATE tour_bookings SET status = 'checked_in', checked_in_at = ?, "
            "updated_at = ? WHERE id = ?",
            (timeutil.format_datetime(checked_at), timeutil.now_stamp(), booking["id"]),
        )
        store.audit(
            actor,
            "status",
            "tour_booking",
            records.record_id(booking),
            {"code": booking["code"], "from": "booked", "to": "checked_in"},
        )
    return get_booking(store.conn, code)


def no_show_booking(
    store: Store,
    actor: str,
    code: str,
    *,
    reason: str | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Mark a party no-show; the whole total stays as the fee."""
    clean_reason = validation.optional_text(reason, "reason", max_length=300)
    settled_at = moment(at, "at")
    with store.write_transaction():
        booking = get_booking(store.conn, code)
        _require_booked(booking, "no-show")
        if booking["departure_status"] not in ("confirmed", "departed"):
            raise ConflictError(
                f"departure {booking['departure_code']} is "
                f"{booking['departure_status']}; no-shows settle once confirmed",
                code="departure_not_confirmed",
            )
        _settle(
            store,
            actor,
            booking,
            status="no_show",
            fee_cents=num(booking, "total_cents"),
            refund_cents=0,
            reason=clean_reason,
            at_text=timeutil.format_datetime(settled_at),
        )
    return get_booking(store.conn, code)
