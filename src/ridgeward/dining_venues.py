"""Dining venues, their menus, and the items on those menus.

A venue sits in a zone with a seat count that reservations and tab
covers are measured against. Its status is earned in one direction:
``open`` requires at least one available menu item, so a venue is
registered closed or seasonal, given a menu with something on it,
and only then opened -- and 86-ing the last available item of an
open venue is refused, because the open sign would be lying. Menus
carry a service window in exact minutes after midnight. Items carry
an exact-cent price, allergen and dietary sets, a prep time, and
availability; repricing an item never rewrites tab lines already
sold at the old price, because lines snapshot what was charged.
"""

from __future__ import annotations

import sqlite3

from ridgeward import dining_common as dc
from ridgeward import records, validation, zones
from ridgeward import vocab_dining as vocab
from ridgeward.errors import ConflictError
from ridgeward.store import Store

_VENUE_SELECT = (
    "SELECT v.*, z.code AS zone_code, "
    "(SELECT COUNT(*) FROM dining_menus m WHERE m.venue_id = v.id) AS menus_count, "
    "(SELECT COUNT(*) FROM dining_items i JOIN dining_menus m ON m.id = i.menu_id "
    "WHERE m.venue_id = v.id) AS items_count, "
    "(SELECT COUNT(*) FROM dining_items i JOIN dining_menus m ON m.id = i.menu_id "
    "WHERE m.venue_id = v.id AND i.available = 1) AS available_items, "
    "(SELECT COUNT(*) FROM dining_tabs t WHERE t.venue_id = v.id "
    "AND t.status = 'open') AS open_tabs, "
    "(SELECT COUNT(*) FROM dining_reservations r WHERE r.venue_id = v.id "
    "AND r.status IN ('booked', 'seated')) AS live_reservations, "
    "(SELECT COUNT(*) FROM dining_ingredients g WHERE g.venue_id = v.id "
    "AND g.stock_units < g.par_units) AS low_stock_items, "
    "(SELECT COUNT(*) FROM dining_roster_shifts s WHERE s.venue_id = v.id) "
    "AS roster_shifts FROM dining_venues v JOIN zones z ON z.id = v.zone_id "
)
_VENUE_FIELDS = (
    "id",
    "code",
    "name",
    "kind",
    "zone_code",
    "seats",
    "status",
    "menus_count",
    "items_count",
    "available_items",
    "open_tabs",
    "live_reservations",
    "low_stock_items",
    "roster_shifts",
    "notes",
)


def get_venue(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _VENUE_SELECT + "WHERE v.code = ?", code, "dining venue", "venue_not_found"
    )
    return records.row_dict(row, _VENUE_FIELDS)


def available_item_count(conn: sqlite3.Connection, venue_pk: int) -> int:
    """Available items across every menu of one venue."""
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM dining_items i "
        "JOIN dining_menus m ON m.id = i.menu_id "
        "WHERE m.venue_id = ? AND i.available = 1",
        (venue_pk,),
    ).fetchone()
    return int(row["n"])


def require_openable(conn: sqlite3.Connection, venue: dict[str, object]) -> None:
    """Opening is earned: something must actually be servable."""
    if available_item_count(conn, records.record_id(venue)) == 0:
        raise ConflictError(
            f"venue {venue['code']} cannot open with no available menu item",
            code="venue_no_available_items",
        )


def create_venue(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    zone_code: str,
    seats: int,
    status: str = "closed",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "venue code")
    clean_name = validation.require_text(name, "name", max_length=160)
    clean_kind = validation.require_choice(kind, "kind", vocab.VENUE_KINDS)
    clean_seats = validation.require_int(seats, "seats", minimum=1, maximum=vocab.MAX_SEATS)
    clean_status = validation.require_choice(status, "status", vocab.VENUE_STATUSES)
    if clean_status == "open":
        # A brand-new venue has no menu yet, so the earned-open rule
        # refuses here exactly as it would on a later update.
        raise ConflictError(
            f"venue {clean_code} cannot open with no available menu item",
            code="venue_no_available_items",
        )
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code)
        records.ensure_code_available(
            store.conn, "dining_venues", clean_code, "dining venue", "duplicate_venue_code"
        )
        store.insert_register(
            actor,
            "dining_venue",
            "INSERT INTO dining_venues(code, name, kind, zone_id, seats, status, "
            "notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_name,
                clean_kind,
                zone_pk,
                clean_seats,
                clean_status,
                validation.optional_text(notes, "notes"),
            ),
            clean_code,
        )
    return get_venue(store.conn, clean_code)


def list_venues(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    kind: str | None = None,
    zone_code: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.VENUE_STATUSES)
    clean_kind = validation.optional_choice(kind, "kind", vocab.VENUE_KINDS)
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    return records.filtered_rows(
        conn,
        _VENUE_SELECT,
        _VENUE_FIELDS,
        (("v.status", clean_status), ("v.kind", clean_kind), ("v.zone_id", zone_pk)),
        search_pattern=validation.search_pattern(search),
        search_columns=("v.code", "v.name"),
        order_by="v.code",
    )


def _seats_floor(conn: sqlite3.Connection, venue_pk: int) -> int:
    """Seats already promised to live reservations and open tabs."""
    row = conn.execute(
        "SELECT MAX(promised) AS floor_seats FROM ("
        "SELECT COALESCE(MAX(party_size), 0) AS promised FROM dining_reservations "
        "WHERE venue_id = ? AND status IN ('booked', 'seated') "
        "UNION ALL SELECT COALESCE(MAX(covers), 0) FROM dining_tabs "
        "WHERE venue_id = ? AND status = 'open')",
        (venue_pk, venue_pk),
    ).fetchone()
    return int(row["floor_seats"] or 0)


def update_venue(
    store: Store,
    actor: str,
    code: str,
    *,
    name: str | None = None,
    kind: str | None = None,
    seats: int | None = None,
    status: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Correct a venue, resize it, or move its status.

    Opening re-checks the earned rule against the live menu, and
    shrinking seats below a party already promised a table (or a
    tab already seated) is refused instead of overbooking quietly.
    """
    updates: dict[str, object] = {}
    if name is not None:
        updates["name"] = validation.require_text(name, "name", max_length=160)
    if kind is not None:
        updates["kind"] = validation.require_choice(kind, "kind", vocab.VENUE_KINDS)
    if seats is not None:
        updates["seats"] = validation.require_int(
            seats, "seats", minimum=1, maximum=vocab.MAX_SEATS
        )
    if status is not None:
        updates["status"] = validation.require_choice(status, "status", vocab.VENUE_STATUSES)
    if notes is not None:
        updates["notes"] = validation.optional_text(notes, "notes")
    with store.write_transaction():
        venue = get_venue(store.conn, code)
        if updates.get("status") == "open" and venue["status"] != "open":
            require_openable(store.conn, venue)
        new_seats = updates.get("seats")
        if isinstance(new_seats, int):
            floor = _seats_floor(store.conn, records.record_id(venue))
            if new_seats < floor:
                raise ConflictError(
                    f"venue {venue['code']} seats {new_seats} below {floor} already promised",
                    code="seats_below_bookings",
                )
        dc.apply_updates(
            store,
            actor,
            table="dining_venues",
            entity="dining_venue",
            record=venue,
            updates=updates,
        )
    return get_venue(store.conn, code)
