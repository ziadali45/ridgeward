"""Lodge catalogue: properties, room types, and rate seasons.

A property is the building guests book into; a room type is
what they actually reserve, with an exact guest capacity and
base-rate cents per night; a rate season scales that base
rate by exact basis points over an inclusive date range.
Seasons for one room type never overlap, so every night has
at most one multiplier and pricing is never ambiguous.
Closing or retiring a property or room type never rewrites
reservations already sold; confirmation and check-in
re-check the catalogue state they depend on.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import records, timeutil, validation
from ridgeward.dining_common import mapped_getter
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.lodge_common import (
    apply_updates,
    clean_name,
    clean_notes,
    move_status,
    register,
    require_reason,
)
from ridgeward.store import Store
from ridgeward.vocab_lodge import (
    BED_KINDS,
    MAX_BASE_RATE_CENTS,
    MAX_MULTIPLIER_BPS,
    MAX_ROOM_TYPE_CAPACITY,
    MAX_SEASON_DAYS,
    MIN_MULTIPLIER_BPS,
    PROPERTY_KINDS,
    PROPERTY_STATUSES,
    PROPERTY_TRANSITIONS,
    ROOM_TYPE_STATUSES,
)

_PROPERTY_SELECT = (
    "SELECT p.*, "
    "(SELECT COUNT(*) FROM lodge_room_types t WHERE t.property_id = p.id) AS room_types, "
    "(SELECT COUNT(*) FROM lodge_rooms r WHERE r.property_id = p.id) AS rooms, "
    "(SELECT COUNT(*) FROM lodge_rooms r WHERE r.property_id = p.id "
    "AND r.status = 'ready') AS rooms_ready, "
    "(SELECT COUNT(*) FROM lodge_rooms r WHERE r.property_id = p.id "
    "AND r.status = 'occupied') AS rooms_occupied, "
    "(SELECT COUNT(*) FROM lodge_reservations v WHERE v.property_id = p.id "
    "AND v.status IN ('held', 'confirmed', 'checked_in')) AS live_reservations "
    "FROM lodge_properties p "
)
_PROPERTY_FIELDS = tuple(
    "id code name kind status status_reason room_types rooms rooms_ready "
    "rooms_occupied live_reservations notes".split()
)
get_property = mapped_getter(
    _PROPERTY_SELECT + "WHERE p.code = ?", "lodge property", "property_not_found",
    lambda row: records.row_dict(row, _PROPERTY_FIELDS),
)


def create_property(
    store: Store, actor: str, *, code: str, name: str, kind: str, notes: str = ""
) -> dict[str, object]:
    clean_code = validation.require_code(code, "property code")
    values = (
        clean_code,
        clean_name(name),
        validation.require_choice(kind, "kind", PROPERTY_KINDS),
        clean_notes(notes),
    )
    with store.write_transaction():
        register(
            store, actor, "property", clean_code,
            sql=(
                "INSERT INTO lodge_properties(code, name, kind, status, notes, "
                "created_at, updated_at) VALUES (?, ?, ?, 'open', ?, ?, ?)"
            ),
            values=values,
        )
    return get_property(store.conn, clean_code)


def list_properties(
    conn: sqlite3.Connection,
    *,
    kind: str | None = None,
    status: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    return records.filtered_rows(
        conn, _PROPERTY_SELECT, _PROPERTY_FIELDS,
        (
            ("p.kind", validation.optional_choice(kind, "kind", PROPERTY_KINDS)),
            ("p.status", validation.optional_choice(status, "status", PROPERTY_STATUSES)),
        ),
        search_pattern=validation.search_pattern(search),
        search_columns=("p.code", "p.name"),
        order_by="p.code",
    )


def update_property(
    store: Store,
    actor: str,
    property_code: str,
    *,
    name: str | None = None,
    status: str | None = None,
    reason: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Rename, close, maintain, reopen, or retire a property.

    Kind is identity: a chalet does not become a hotel by
    update. Closing, maintenance, and retiring state why;
    maintenance returns through ``closed``.
    """
    clean_status = (
        validation.require_choice(status, "status", PROPERTY_STATUSES) if status else None
    )
    clean_reason = (
        require_reason(reason, f"move a property to {clean_status}")
        if clean_status in ("closed", "maintenance", "retired")
        else validation.optional_text(reason, "reason", max_length=300)
    )
    updates = validation.collect_updates(
        ("name", name, clean_name), ("notes", notes, clean_notes)
    )
    if clean_status is None and not updates:
        raise ValidationError("nothing to update", code="no_changes")
    with store.write_transaction():
        prop = get_property(store.conn, property_code)
        if updates:
            apply_updates(
                store, actor, table="lodge_properties", entity="lodge_property",
                record=prop, updates=updates,
            )
            prop = get_property(store.conn, property_code)
        if clean_status is not None and clean_status != prop["status"]:
            records.require_transition(PROPERTY_TRANSITIONS, prop, clean_status, "lodge property")
            move_status(store, actor, "property", prop, clean_status, clean_reason)
        elif clean_status is not None and not updates:
            raise ValidationError("nothing to update", code="no_changes")
    return get_property(store.conn, property_code)


def require_open_property(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    """A property that may sell stays: exists and open."""
    prop = get_property(conn, code)
    records.require_status(prop, "open", "lodge property", "property_not_open")
    return prop
