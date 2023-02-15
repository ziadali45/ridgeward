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

from ridgeward import records, validation
from ridgeward.banquet_common import (
    apply_updates,
    clean_name,
    clean_notes,
    clean_set,
    register,
    stored_list,
)
from ridgeward.dining_common import mapped_getter
from ridgeward.errors import ConflictError
from ridgeward.store import Store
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
    package["inclusions"] = stored_list(row["inclusions"])
    return package


get_package = mapped_getter(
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
        clean_name(name),
        validation.require_choice(kind, "kind", PACKAGE_KINDS),
        validation.require_int(
            per_head_cents, "per_head_cents", minimum=0, maximum=MAX_PER_HEAD_CENTS
        ),
        validation.require_int(
            minimum_guests, "minimum_guests", minimum=1, maximum=MAX_MINIMUM_GUESTS
        ),
        clean_set(inclusions, "inclusions", INCLUSIONS),
        clean_notes(notes),
    )
    with store.write_transaction():
        register(
            store,
            actor,
            "package",
            clean_code,
            sql=(
                "INSERT INTO banquet_packages(code, name, kind, per_head_cents, "
                "minimum_guests, inclusions, status, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)"
            ),
            values=values,
        )
    return get_package(store.conn, clean_code)


def list_packages(
    conn: sqlite3.Connection,
    *,
    kind: str | None = None,
    status: str | None = None,
    inclusion: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    rows = records.filtered_rows(
        conn,
        _PACKAGE_SELECT,
        _PACKAGE_FIELDS,
        (
            ("p.kind", validation.optional_choice(kind, "kind", PACKAGE_KINDS)),
            ("p.status", validation.optional_choice(status, "status", PACKAGE_STATUSES)),
        ),
        search_pattern=validation.search_pattern(search),
        search_columns=("p.code", "p.name"),
        order_by="p.code",
        mapper=_package_dict,
    )
    wanted = validation.optional_choice(inclusion, "inclusion", INCLUSIONS)
    if wanted is None:
        return rows
    return [
        row
        for row in rows
        if isinstance(row["inclusions"], list) and wanted in row["inclusions"]
    ]


def update_package(
    store: Store,
    actor: str,
    package_code: str,
    *,
    name: str | None = None,
    per_head_cents: int | None = None,
    minimum_guests: int | None = None,
    inclusions: tuple[str, ...] | None = None,
    status: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Correct a package, reprice it, or retire it.

    Kind is identity, not a correction: a wedding package does
    not become a gala package by update, because its bookings
    earned their inclusions from the kind as sold. Retiring
    follows the transition table and is terminal.
    """
    updates = validation.collect_updates(
        ("name", name, clean_name),
        ("per_head_cents", per_head_cents, validation.bounded("per_head_cents", MAX_PER_HEAD_CENTS)),
        (
            "minimum_guests",
            minimum_guests,
            validation.bounded("minimum_guests", MAX_MINIMUM_GUESTS, 1),
        ),
        ("status", status, validation.choice("status", PACKAGE_STATUSES)),
        ("notes", notes, clean_notes),
    )
    if inclusions is not None:
        updates["inclusions"] = clean_set(inclusions, "inclusions", INCLUSIONS)
    with store.write_transaction():
        package = get_package(store.conn, package_code)
        # The view exposes the set as a list; compare like with like
        # so restating the same inclusions is a no-op.
        comparable = dict(package)
        stored = package["inclusions"]
        comparable["inclusions"] = ",".join(stored) if isinstance(stored, list) else ""
        new_status = updates.get("status")
        if isinstance(new_status, str) and new_status != package["status"]:
            records.require_transition(
                _PACKAGE_TRANSITIONS, package, new_status, "banquet package"
            )
        apply_updates(
            store,
            actor,
            table="banquet_packages",
            entity="banquet_package",
            record=comparable,
            updates=updates,
        )
    return get_package(store.conn, package_code)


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
    minimum = int(str(package["minimum_guests"]))
    if guests < minimum:
        raise ConflictError(
            f"package {package['code']} serves at least {minimum} guests, "
            f"booking has {guests}",
            code="below_minimum_guests",
        )
