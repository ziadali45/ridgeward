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

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.dining_common import mapped_getter
from ridgeward.errors import ConflictError
from ridgeward.register_lists import window_listing
from ridgeward.store import Store
from ridgeward.tour_common import EQUIPMENT_OUTSTANDING, booking_money, discount_pct, manifest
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
    f"(SELECT COALESCE({EQUIPMENT_OUTSTANDING}, 0) "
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


def _booking_dict(row: records.Row) -> dict[str, object]:
    booking = records.row_dict(row, _BOOKING_FIELDS)
    booking["waiver_signed"] = bool(booking["waiver_signed"])
    booking["discount_pct"] = discount_pct(dc.num(booking, "party_size"))
    booking["net_cents"] = dc.num(booking, "total_cents") - dc.num(booking, "refund_cents")
    return booking


get_booking = mapped_getter(
    _BOOKING_SELECT + "WHERE b.code = ?", "tour booking", "booking_not_found", _booking_dict
)


def create_booking(
    store: Store,
    actor: str,
    *,
    party_size: int,
    code: str,
    departure_code: str,
    guest_name: str,
    ability_level: str,
    youngest_age: int,
    waiver_signed: bool = False,
    contact: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "booking code")
    guest = dc.clean_guest(guest_name)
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
        if youngest < dc.num(product, "min_age"):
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
        capacity = dc.num(departure, "capacity")
        if live + party > capacity:
            raise ConflictError(
                f"departure {departure['code']} has {capacity - live} seat(s) left, "
                f"party needs {party}",
                code="capacity_exceeded",
            )
        unit_price = dc.num(product, "price_cents")
        money = booking_money(unit_price, party)
        dc.create_coded(
            store,
            actor,
            table="tour_bookings",
            entity="tour_booking",
            label="tour booking",
            duplicate_code="duplicate_booking_code",
            code=clean_code,
            columns=(
                "code departure_id guest_name party_size ability_level youngest_age "
                "waiver_signed waiver_signed_at status unit_price_cents gross_cents "
                "discount_cents total_cents contact notes "
            ),
            literals={"status": "booked"},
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
                dc.clean_notes(notes),
            ),
        )
    return get_booking(store.conn, clean_code)


list_bookings = window_listing(
    _BOOKING_SELECT,
    (
        (
            "departure_code",
            "b.departure_id",
            records.id_filter(get_departure),
        ),
        ("status", "b.status", BOOKING_STATUSES),
    ),
    date_column="d.starts_at",
    order_by="d.starts_at, b.code",
    search_columns=("b.code", "b.guest_name"),
    mapper=_booking_dict,
)
