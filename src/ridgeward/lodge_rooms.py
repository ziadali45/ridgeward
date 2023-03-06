"""Physical lodge rooms: floor, features, earned readiness.

A room belongs to one property and one room type -- the type
must belong to that same property, so a room can never sell
another building's capacity. Rooms start ``dirty``; ``ready``
is earned only by a cleaned housekeeping task passing
inspection, and ``occupied`` only by check-in, so the manual
update path can dirty, maintain, take out of service, or
retire a room but can never assert it clean or occupied.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, validation
from ridgeward.dining_common import mapped_getter
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.lodge_catalog import get_property, get_room_type
from ridgeward.lodge_common import (
    apply_updates,
    clean_notes,
    clean_set,
    move_status,
    register,
    require_reason,
    stored_list,
)
from ridgeward.store import Store
from ridgeward.vocab_lodge import (
    MAX_FLOOR,
    MIN_FLOOR,
    ROOM_FEATURES,
    ROOM_MANUAL_TRANSITIONS,
    ROOM_STATUSES,
)

_ROOM_SELECT = (
    "SELECT r.*, p.code AS property_code, t.code AS room_type_code, "
    "t.capacity AS capacity, t.base_rate_cents AS base_rate_cents, "
    "(SELECT COUNT(*) FROM lodge_housekeeping_tasks h WHERE h.room_id = r.id "
    "AND h.status IN ('pending', 'in_progress', 'cleaned')) AS open_tasks, "
    "(SELECT COUNT(*) FROM lodge_reservations v WHERE v.room_id = r.id) "
    "AS stays, "
    "(SELECT v.code FROM lodge_reservations v WHERE v.room_id = r.id "
    "AND v.status = 'checked_in' ORDER BY v.id DESC LIMIT 1) AS current_reservation "
    "FROM lodge_rooms r "
    "JOIN lodge_properties p ON p.id = r.property_id "
    "JOIN lodge_room_types t ON t.id = r.room_type_id "
)
_ROOM_FIELDS_TEXT = (
    "id code property_code room_type_code capacity base_rate_cents floor "
    "status status_reason open_tasks stays current_reservation notes"
)
_ROOM_FIELDS = tuple(_ROOM_FIELDS_TEXT.split())


def _room_dict(row: sqlite3.Row) -> dict[str, object]:
    room = records.row_dict(row, _ROOM_FIELDS)
    room["features"] = stored_list(row["features"])
    room["is_ready"] = room["status"] == "ready"
    return room


get_room = mapped_getter(
    _ROOM_SELECT + "WHERE r.code = ?", "lodge room", "room_not_found", _room_dict
)


def create_room(
    store: Store,
    actor: str,
    *,
    code: str,
    property_code: str,
    room_type_code: str,
    floor: int,
    features: tuple[str, ...] = (),
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "room code")
    clean_floor = validation.require_int(floor, "floor", minimum=MIN_FLOOR, maximum=MAX_FLOOR)
    clean_features = clean_set(features, "features", ROOM_FEATURES)
    with store.write_transaction():
        prop = get_property(store.conn, property_code)
        room_type = get_room_type(store.conn, room_type_code)
        if room_type["property_code"] != prop["code"]:
            raise ConflictError(
                f"room type {room_type_code} belongs to property "
                f"{room_type['property_code']}, not {property_code}",
                code="room_type_property_mismatch",
            )
        register(
            store,
            actor,
            "room",
            clean_code,
            sql=(
                "INSERT INTO lodge_rooms(code, property_id, room_type_id, floor, "
                "features, status, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, 'dirty', ?, ?, ?)"
            ),
            values=(
                clean_code,
                records.record_id(prop),
                records.record_id(room_type),
                clean_floor,
                clean_features,
                clean_notes(notes),
            ),
        )
    return get_room(store.conn, clean_code)


def list_rooms(
    conn: sqlite3.Connection,
    *,
    property_code: str | None = None,
    room_type_code: str | None = None,
    status: str | None = None,
    floor: int | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    property_pk = records.record_id(get_property(conn, property_code)) if property_code else None
    type_pk = records.record_id(get_room_type(conn, room_type_code)) if room_type_code else None
    clean_floor = validation.optional_int(floor, "floor", minimum=MIN_FLOOR, maximum=MAX_FLOOR)
    return records.filtered_rows(
        conn,
        _ROOM_SELECT,
        _ROOM_FIELDS,
        (
            ("r.property_id", property_pk),
            ("r.room_type_id", type_pk),
            ("r.status", validation.optional_choice(status, "status", ROOM_STATUSES)),
            ("r.floor", clean_floor),
        ),
        search_pattern=validation.search_pattern(search),
        search_columns=("r.code",),
        order_by="r.floor",
        mapper=_room_dict,
    )


def update_room(
    store: Store,
    actor: str,
    room_code: str,
    *,
    floor: int | None = None,
    features: tuple[str, ...] | None = None,
    status: str | None = None,
    reason: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Refloor, refeature, dirty, maintain, shelve, or retire a room.

    ``ready`` and ``occupied`` are refused as manual targets
    with their own codes, because both are earned states;
    every manual move away from service states why.
    """
    clean_status = validation.require_choice(status, "status", ROOM_STATUSES) if status else None
    if clean_status == "ready":
        raise ConflictError(
            "a room becomes ready only after inspected cleaning", code="room_ready_earned"
        )
    if clean_status == "occupied":
        raise ConflictError(
            "a room becomes occupied only through check-in", code="room_occupied_earned"
        )
    clean_reason = (
        require_reason(reason, f"move a room to {clean_status}")
        if clean_status is not None
        else validation.optional_text(reason, "reason", max_length=300)
    )
    updates = validation.collect_updates(
        ("floor", floor, validation.bounded("floor", MAX_FLOOR, MIN_FLOOR)),
        ("notes", notes, clean_notes),
    )
    if features is not None:
        updates["features"] = clean_set(features, "features", ROOM_FEATURES)
    if clean_status is None and not updates:
        raise ValidationError("nothing to update", code="no_changes")
    with store.write_transaction():
        room = get_room(store.conn, room_code)
        # apply_updates compares stored values; features compare
        # as the stored comma-joined string, not the list view.
        if "features" in updates:
            stored = store.conn.execute(
                "SELECT features FROM lodge_rooms WHERE id = ?", (room["id"],)
            ).fetchone()
            room = {**room, "features": str(stored["features"])}
        if updates:
            apply_updates(
                store,
                actor,
                table="lodge_rooms",
                entity="lodge_room",
                record=room,
                updates=updates,
            )
            room = get_room(store.conn, room_code)
        if clean_status is not None and clean_status != room["status"]:
            records.require_transition(ROOM_MANUAL_TRANSITIONS, room, clean_status, "lodge room")
            move_status(store, actor, "room", room, clean_status, clean_reason)
        elif clean_status is not None and not updates:
            raise ValidationError("nothing to update", code="no_changes")
    return get_room(store.conn, room_code)


def require_ready_room(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    """A room a guest may be checked into: inspected clean."""
    room = get_room(conn, code)
    records.require_status(room, "ready", "lodge room", "room_not_ready")
    return room
