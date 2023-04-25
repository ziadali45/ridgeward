"""Banquet packages: per-head price, minimum guests, inclusions.

A package is the catalogue entry bookings are made from: kind
(wedding, corporate, gala, social), exact-cent price per head,
the minimum guest count it will serve, and what it includes
(ceremony, catering, bar, cake, flowers, music, rentals,
lighting, coordinator, tasting). Booking snapshots the per-head
price and the minimum, so repricing a package never rewrites
a booking already sold. Retiring a package stops new bookings
and blocks confirmation of enquiries still holding it, while
confirmed events run on their snapshot. Inclusions are stored
in vocabulary order; an unknown value or a repeat is refused
rather than silently cleaned up.
"""

from __future__ import annotations

import sqlite3

from ridgeward import dining_common as dc
from ridgeward import records, validation
from ridgeward.banquet_common import (
    register,
    updater,
)
from ridgeward.errors import ConflictError
from ridgeward.register_lists import listing, set_filter
from ridgeward.store import Store
from ridgeward.ticketing_common import num
from ridgeward.vocab_banquet import (
    INCLUSIONS,
    MAX_MINIMUM_GUESTS,
    MAX_PER_HEAD_CENTS,
    PACKAGE_KINDS,
    PACKAGE_STATUSES,
)

_PACKAGE_SELECT = (
    "SELECT p.*, "
    "(SELECT COUNT(*) FROM banquet_bookings b WHERE b.package_id = p.id) "
    "AS bookings_count, "
    "(SELECT COUNT(*) FROM banquet_bookings b WHERE b.package_id = p.id "
    "AND b.status IN ('enquiry', 'confirmed')) AS live_bookings, "
    "(SELECT COALESCE(SUM(b.guests), 0) FROM banquet_bookings b "
    "WHERE b.package_id = p.id AND b.status IN ('enquiry', 'confirmed')) "
    "AS live_guests, "
    "(SELECT COALESCE(SUM(b.package_cents), 0) FROM banquet_bookings b "
    "WHERE b.package_id = p.id AND b.status != 'cancelled') AS booked_cents "
    "FROM banquet_packages p "
)
_PACKAGE_FIELDS_TEXT = (
    "id code name kind per_head_cents minimum_guests status "
    "bookings_count live_bookings live_guests booked_cents notes"
)
_PACKAGE_FIELDS: tuple[str, ...] = tuple(_PACKAGE_FIELDS_TEXT.split())
# Retiring is terminal: an active package may retire, never return.
_PACKAGE_TRANSITIONS: dict[str, tuple[str, ...]] = {"active": ("retired",), "retired": ()}


def _package_dict(row: sqlite3.Row) -> dict[str, object]:
    package = records.row_dict(row, _PACKAGE_FIELDS)
    package["inclusions"] = dc.stored_list(row["inclusions"])
    return package


get_package = dc.mapped_getter(
    _PACKAGE_SELECT + "WHERE p.code = ?", "banquet package", "package_not_found", _package_dict
)


def create_package(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    per_head_cents: int,
    minimum_guests: int,
    inclusions: tuple[str, ...] = (),
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "package code")
    values = (
        clean_code,
        dc.clean_name(name),
        validation.require_choice(kind, "kind", PACKAGE_KINDS),
        validation.require_int(
            per_head_cents, "per_head_cents", minimum=0, maximum=MAX_PER_HEAD_CENTS
        ),
        validation.require_int(
            minimum_guests, "minimum_guests", minimum=1, maximum=MAX_MINIMUM_GUESTS
        ),
        dc.clean_set(inclusions, "inclusions", INCLUSIONS),
        dc.clean_notes(notes),
    )
    with store.write_transaction():
        register(
            store,
            actor,
            "package",
            clean_code,
            columns="code name kind per_head_cents minimum_guests inclusions status notes",
            literals={"status": "active"},
            values=values,
        )
    return get_package(store.conn, clean_code)


list_packages = listing(
    _PACKAGE_SELECT,
    _PACKAGE_FIELDS,
    (("kind", "p.kind", PACKAGE_KINDS), ("status", "p.status", PACKAGE_STATUSES)),
    mapper=_package_dict,
    postprocess=set_filter("inclusions", "inclusion", INCLUSIONS),
    extra_defaults={"inclusion": None},
)


update_package = updater(
    "package",
    get_package,
    (
        ("name", dc.clean_name),
        ("per_head_cents", validation.bounded("per_head_cents", MAX_PER_HEAD_CENTS)),
        ("minimum_guests", validation.bounded("minimum_guests", MAX_MINIMUM_GUESTS, 1)),
        ("status", validation.choice("status", PACKAGE_STATUSES)),
        ("notes", dc.clean_notes),
    ),
    _PACKAGE_TRANSITIONS,
    "banquet package",
    set_fields=(("inclusions", INCLUSIONS),),
)


def require_active_package(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    """A package that may take or confirm a booking: active."""
    package = get_package(conn, code)
    if package["status"] != "active":
        raise ConflictError(
            f"banquet package {package['code']} is retired and takes no bookings",
            code="package_retired",
        )
    return package


def require_minimum_guests(package: dict[str, object], guests: int) -> None:
    """The guest count meets the package minimum exactly or refuses."""
    minimum = num(package, "minimum_guests")
    if guests < minimum:
        raise ConflictError(
            f"package {package['code']} serves at least {minimum} guests, booking has {guests}",
            code="below_minimum_guests",
        )
