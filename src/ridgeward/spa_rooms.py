"""Spa treatment rooms: zone, kind, capacity, and status.

A room is where treatments happen: a treatment or couples room,
a sauna, a pool, a hydro room, or a relaxation room, in a wet,
dry, quiet, thermal, or garden zone, holding an exact guest
capacity. Rooms start ``closed``; opening is a deliberate move,
and for a pool it is earned -- the latest water check on the day
must be in range, so a pool with no check today, or an
out-of-range latest check, refuses to open however clean it
looks. Maintenance returns through ``closed`` so reopening
re-earns that check, and retiring is terminal. Closing or
retiring a room never rewrites its bookings; they settle on
their own terms and confirmation re-checks the room.
"""

from __future__ import annotations

import sqlite3

from ridgeward import dining_common, records, timeutil, validation
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.spa_common import (
    apply_updates,
    clean_name,
    clean_notes,
    latest_water_check,
    moment,
    move_status,
    num,
    register,
    require_pool_ready,
    require_reason,
)
from ridgeward.store import Store
from ridgeward.vocab_spa import (
    MAX_ROOM_CAPACITY,
    POOL_ROOM_KIND,
    ROOM_KINDS,
    ROOM_STATUSES,
    ROOM_TRANSITIONS,
    ROOM_ZONES,
)

_ROOM_SELECT = (
    "SELECT r.*, "
    "(SELECT COUNT(*) FROM spa_bookings b WHERE b.room_id = r.id) AS bookings_count, "
    "(SELECT COUNT(*) FROM spa_bookings b WHERE b.room_id = r.id "
    "AND b.status IN ('booked', 'confirmed')) AS live_bookings, "
    "(SELECT COALESCE(SUM(b.duration_minutes), 0) FROM spa_bookings b "
    "WHERE b.room_id = r.id AND b.status IN ('booked', 'confirmed', 'completed')) "
    "AS booked_minutes, "
    "(SELECT COUNT(*) FROM spa_water_checks w WHERE w.room_id = r.id) AS water_checks, "
    "(SELECT COUNT(*) FROM spa_water_checks w WHERE w.room_id = r.id "
    "AND w.in_range = 0) AS water_out_of_range "
    "FROM spa_rooms r "
)
_ROOM_FIELDS_TEXT = (
    "id code name zone kind capacity status status_reason bookings_count "
    "live_bookings booked_minutes water_checks water_out_of_range notes"
)
_ROOM_FIELDS: tuple[str, ...] = tuple(_ROOM_FIELDS_TEXT.split())


def _room_dict(row: sqlite3.Row) -> dict[str, object]:
    room = records.row_dict(row, _ROOM_FIELDS)
    room["is_pool"] = room["kind"] == POOL_ROOM_KIND
    return room


_get_raw = dining_common.mapped_getter(
    _ROOM_SELECT + "WHERE r.code = ?", "spa room", "room_not_found", _room_dict
)


def _attach_latest_check(conn: sqlite3.Connection, room: dict[str, object]) -> None:
    """Attach the newest water check, or explicit nulls, to a room."""
    check = latest_water_check(conn, records.record_id(room))
    if check is None:
        room["latest_checked_at"] = None
        room["latest_chlorine_x10"] = None
        room["latest_ph_x10"] = None
        room["latest_in_range"] = None
        return
    room["latest_checked_at"] = str(check["checked_at"])
    room["latest_chlorine_x10"] = int(check["chlorine_x10"])
    room["latest_ph_x10"] = int(check["ph_x10"])
    room["latest_in_range"] = bool(int(check["in_range"]))


def get_room(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    room = _get_raw(conn, code)
    _attach_latest_check(conn, room)
    return room


def create_room(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    zone: str,
    kind: str,
    capacity: int,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "room code")
    notes_clean = clean_notes(notes)
    values = (
        clean_code,
        clean_name(name),
        validation.require_choice(zone, "zone", ROOM_ZONES),
        validation.require_choice(kind, "kind", ROOM_KINDS),
        validation.require_int(capacity, "capacity", minimum=1, maximum=MAX_ROOM_CAPACITY),
        notes_clean,
    )
    with store.write_transaction():
        register(
            store,
            actor,
            "room",
            clean_code,
            sql=(
                "INSERT INTO spa_rooms(code, name, zone, kind, capacity, status, "
                "notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, 'closed', ?, ?, ?)"
            ),
            values=values,
        )
    return get_room(store.conn, clean_code)


def list_rooms(
    conn: sqlite3.Connection,
    *,
    kind: str | None = None,
    zone: str | None = None,
    status: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    rows = records.filtered_rows(
        conn,
        _ROOM_SELECT,
        _ROOM_FIELDS,
        (
            ("r.kind", validation.optional_choice(kind, "kind", ROOM_KINDS)),
            ("r.zone", validation.optional_choice(zone, "zone", ROOM_ZONES)),
            ("r.status", validation.optional_choice(status, "status", ROOM_STATUSES)),
        ),
        search_pattern=validation.search_pattern(search),
        search_columns=("r.code", "r.name"),
        order_by="r.code",
        mapper=_room_dict,
    )
    for room in rows:
        _attach_latest_check(conn, room)
    return rows


def update_room(
    store: Store,
    actor: str,
    room_code: str,
    *,
    name: str | None = None,
    capacity: int | None = None,
    status: str | None = None,
    reason: str | None = None,
    at: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Rename, resize, open, close, maintain, or retire a room.

    Kind and zone are identity, not corrections: a pool does
    not become a sauna by update, because its water checks and
    bookings earned their rules from the kind. Opening a pool
    is earned by an in-range latest water check on the day of
    ``at`` (today by default); closing, maintenance, and
    retiring always state why.
    """
    clean_status = validation.require_choice(status, "status", ROOM_STATUSES) if status else None
    clean_reason = (
        require_reason(reason, f"move a room to {clean_status}")
        if clean_status in ("closed", "maintenance", "retired")
        else validation.optional_text(reason, "reason", max_length=300)
    )
    updates = validation.collect_updates(
        ("name", name, clean_name),
        ("capacity", capacity, validation.bounded("capacity", MAX_ROOM_CAPACITY, 1)),
        ("notes", notes, clean_notes),
    )
    if clean_status is None and not updates:
        raise ValidationError("nothing to update", code="no_changes")
    with store.write_transaction():
        room = get_room(store.conn, room_code)
        if updates:
            apply_updates(
                store, actor, table="spa_rooms", entity="spa_room", record=room, updates=updates
            )
            room = get_room(store.conn, room_code)
        if clean_status is not None and clean_status != room["status"]:
            records.require_transition(
                ROOM_TRANSITIONS, str(room["status"]), clean_status, "spa room", str(room["code"])
            )
            if clean_status == "open" and room["kind"] == POOL_ROOM_KIND:
                day = timeutil.format_date(moment(at, "at").date())
                require_pool_ready(store.conn, room, day)
            move_status(
                store,
                actor,
                "room",
                room,
                clean_status,
                clean_reason,
            )
        elif clean_status is not None and not updates:
            raise ValidationError("nothing to update", code="no_changes")
    return get_room(store.conn, room_code)


def require_open_room(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    """A room that may take a booking: exists and open.

    Pool readiness on the booking day is checked by the booking
    path, which knows the date; this is the status half.
    """
    room = get_room(conn, code)
    if room["status"] != "open":
        raise ConflictError(
            f"spa room {room['code']} is {room['status']}, not open", code="room_not_open"
        )
    return room


def room_capacity(room: dict[str, object]) -> int:
    """Exact guest capacity of one room record."""
    return num(room, "capacity")
