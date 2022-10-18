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

import sqlite3

from ridgeward import records, validation
from ridgeward.errors import ConflictError
from ridgeward.store import Store
from ridgeward.tour_common import apply_updates, clean_name, clean_notes, create_coded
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


def create_product(
    store: Store,
    actor: str,
    *,
    code: str,
    duration_minutes: int,
    capacity: int,
    kind: str,
    name: str,
    price_cents: int,
    min_age: int = 0,
    ability_level: str = "first_time",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "product code")
    values = (
        clean_code,
        clean_name(name),
        validation.require_choice(kind, "kind", PRODUCT_KINDS),
        _clean_int(duration_minutes, "duration_minutes"),
        _clean_int(capacity, "capacity"),
        _clean_int(price_cents, "price_cents"),
        _clean_int(min_age, "min_age"),
        validation.require_choice(ability_level, "ability_level", ABILITY_LEVELS),
        clean_notes(notes),
    )
    with store.write_transaction():
        create_coded(
            store,
            actor,
            table="tour_products",
            entity="tour_product",
            label="tour product",
            duplicate_code="duplicate_product_code",
            code=clean_code,
            sql=(
                "INSERT INTO tour_products(code, name, kind, duration_minutes, capacity, "
                "price_cents, min_age, ability_level, status, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)"
            ),
            values=values,
        )
    return get_product(store.conn, clean_code)


def list_products(
    conn: sqlite3.Connection,
    *,
    kind: str | None = None,
    status: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    return records.filtered_rows(
        conn,
        _PRODUCT_SELECT,
        _PRODUCT_FIELDS,
        (
            ("p.kind", validation.optional_choice(kind, "kind", PRODUCT_KINDS)),
            ("p.status", validation.optional_choice(status, "status", PRODUCT_STATUSES)),
        ),
        search_pattern=validation.search_pattern(search),
        search_columns=("p.code", "p.name"),
        order_by="p.code",
    )


def update_product(
    store: Store,
    actor: str,
    product_code: str,
    *,
    duration_minutes: int | None = None,
    name: str | None = None,
    capacity: int | None = None,
    price_cents: int | None = None,
    min_age: int | None = None,
    ability_level: str | None = None,
    status: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Correct a product, reprice it, or retire it.

    Kind is identity, not a correction: a snowcat tour does not
    become a snowshoe tour by update, because scheduled departures
    earned their guide and vehicle rules from the kind. Retiring
    follows the transition table and is terminal.
    """
    updates: dict[str, object] = {}
    if name is not None:
        updates["name"] = clean_name(name)
    if duration_minutes is not None:
        updates["duration_minutes"] = _clean_int(duration_minutes, "duration_minutes")
    if capacity is not None:
        updates["capacity"] = _clean_int(capacity, "capacity")
    if price_cents is not None:
        updates["price_cents"] = _clean_int(price_cents, "price_cents")
    if min_age is not None:
        updates["min_age"] = _clean_int(min_age, "min_age")
    if ability_level is not None:
        updates["ability_level"] = validation.require_choice(
            ability_level, "ability_level", ABILITY_LEVELS
        )
    if status is not None:
        updates["status"] = validation.require_choice(status, "status", PRODUCT_STATUSES)
    if notes is not None:
        updates["notes"] = clean_notes(notes)
    with store.write_transaction():
        product = get_product(store.conn, product_code)
        new_status = updates.get("status")
        if isinstance(new_status, str) and new_status != product["status"]:
            records.require_transition(
                _PRODUCT_TRANSITIONS,
                str(product["status"]),
                new_status,
                "tour product",
                str(product["code"]),
            )
        apply_updates(
            store,
            actor,
            table="tour_products",
            entity="tour_product",
            record=product,
            updates=updates,
        )
    return get_product(store.conn, product_code)


def require_active_product(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    """A product that may take a new departure: exists and active."""
    product = get_product(conn, code)
    if product["status"] != "active":
        raise ConflictError(
            f"tour product {product['code']} is retired and takes no departures",
            code="product_retired",
        )
    return product
