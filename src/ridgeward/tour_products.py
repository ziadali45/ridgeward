"""Tour products: what kind of tour, how long, how many, how much.

A product is the catalogue entry departures are scheduled from:
kind (snowcat, guided ski, snowshoe, night), exact duration
minutes, guest capacity, exact-cent price per guest, minimum age,
and the ability level a party must attest to. Scheduling a
departure snapshots duration and capacity, and booking snapshots
the price, so repricing or resizing a product never rewrites a
tour already sold. Retiring a product stops new departures while
leaving scheduled ones to run or cancel on their own terms.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, validation
from ridgeward.declared_creates import creator, updater
from ridgeward.errors import ConflictError
from ridgeward.register_lists import listing
from ridgeward.vocab_tour import (
    ABILITY_LEVELS,
    MAX_CAPACITY,
    MAX_DURATION_MINUTES,
    MAX_MIN_AGE,
    MAX_PRICE_CENTS,
    MIN_AGE_FLOOR,
    MIN_DURATION_MINUTES,
    PRODUCT_KINDS,
    PRODUCT_STATUSES,
)

_PRODUCT_SELECT = (
    "SELECT p.*, "
    "(SELECT COUNT(*) FROM tour_departures d WHERE d.product_id = p.id) "
    "AS departures_count, "
    "(SELECT COUNT(*) FROM tour_departures d WHERE d.product_id = p.id "
    "AND d.status IN ('scheduled', 'confirmed', 'weather_hold')) "
    "AS live_departures, "
    "(SELECT COALESCE(SUM(b.party_size), 0) FROM tour_bookings b "
    "JOIN tour_departures d ON d.id = b.departure_id "
    "WHERE d.product_id = p.id AND b.status IN ('booked', 'checked_in')) "
    "AS live_guests, "
    "(SELECT COALESCE(SUM(b.total_cents - b.refund_cents), 0) FROM tour_bookings b "
    "JOIN tour_departures d ON d.id = b.departure_id WHERE d.product_id = p.id) "
    "AS net_revenue_cents FROM tour_products p "
)
_PRODUCT_FIELDS_TEXT = (
    "id code name kind duration_minutes capacity price_cents min_age "
    "ability_level status departures_count live_departures live_guests "
    "net_revenue_cents notes"
)
_PRODUCT_FIELDS: tuple[str, ...] = tuple(_PRODUCT_FIELDS_TEXT.split())

get_product = records.code_getter(
    _PRODUCT_SELECT + "WHERE p.code = ?", _PRODUCT_FIELDS, "tour product", "product_not_found"
)


# Retiring is terminal: an active product may retire, never return.
_PRODUCT_TRANSITIONS: dict[str, tuple[str, ...]] = {"active": ("retired",), "retired": ()}
_INT_BOUNDS = {
    "duration_minutes": (MIN_DURATION_MINUTES, MAX_DURATION_MINUTES),
    "capacity": (1, MAX_CAPACITY),
    "price_cents": (0, MAX_PRICE_CENTS),
    "min_age": (MIN_AGE_FLOOR, MAX_MIN_AGE),
}


def _clean_int(value: int, field: str) -> int:
    low, high = _INT_BOUNDS[field]
    return validation.require_int(value, field, minimum=low, maximum=high)


def _int_cleaner(field: str) -> validation.Cleaner:
    low, high = _INT_BOUNDS[field]
    return validation.bounded(field, high, low)


create_product = creator(
    "tour_products",
    "tour_product",
    "tour product",
    "duplicate_product_code",
    get_product,
    (
        ("code", validation.code_field("product code")),
        ("name", dc.clean_name),
        ("kind", validation.choice("kind", PRODUCT_KINDS)),
        ("duration_minutes", lambda v: _clean_int(v, "duration_minutes")),
        ("capacity", lambda v: _clean_int(v, "capacity")),
        ("price_cents", lambda v: _clean_int(v, "price_cents")),
        ("min_age", lambda v: _clean_int(v, "min_age"), 0),
        ("ability_level", validation.choice("ability_level", ABILITY_LEVELS), "first_time"),
        ("notes", dc.clean_notes, ""),
    ),
    "code name kind duration_minutes capacity price_cents min_age ability_level status notes",
    literals={"status": "active"},
)


list_products = listing(
    _PRODUCT_SELECT,
    _PRODUCT_FIELDS,
    (("kind", "p.kind", PRODUCT_KINDS), ("status", "p.status", PRODUCT_STATUSES)),
)


update_product = updater(
    "tour_products",
    "tour_product",
    get_product,
    (
        ("name", dc.clean_name),
        ("duration_minutes", _int_cleaner("duration_minutes")),
        ("capacity", _int_cleaner("capacity")),
        ("price_cents", _int_cleaner("price_cents")),
        ("min_age", _int_cleaner("min_age")),
        ("ability_level", validation.choice("ability_level", ABILITY_LEVELS)),
        ("status", validation.choice("status", PRODUCT_STATUSES)),
        ("notes", dc.clean_notes),
    ),
    transitions=_PRODUCT_TRANSITIONS,
    label="tour product",
)


def require_active_product(conn: records.Connection, code: str) -> dict[str, object]:
    """A product that may take a new departure: exists and active."""
    product = get_product(conn, code)
    if product["status"] != "active":
        raise ConflictError(
            f"tour product {product['code']} is retired and takes no departures",
            code="product_retired",
        )
    return product
