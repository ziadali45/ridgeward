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
from collections.abc import Callable

from ridgeward import dining_common, records, timeutil, validation
from ridgeward import dining_common as dc
from ridgeward.register_lists import listing
from ridgeward.spa_common import (
    latest_water_check,
    register,
    require_pool_ready,
    updater,
)
from ridgeward.store import Store
from ridgeward.ticketing_common import num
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
    notes_clean = dc.clean_notes(notes)
    values = (
        clean_code,
        dc.clean_name(name),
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
            columns="code name zone kind capacity status notes",
            literals={"status": "closed"},
            values=values,
        )
    return get_room(store.conn, clean_code)


def _room_postprocess(
    conn: sqlite3.Connection, rows: list[dict[str, object]], _kw: dict[str, object]
) -> list[dict[str, object]]:
    for room in rows:
        _attach_latest_check(conn, room)
    return rows


list_rooms = listing(
    _ROOM_SELECT,
    _ROOM_FIELDS,
    (
        ("kind", "r.kind", ROOM_KINDS),
        ("zone", "r.zone", ROOM_ZONES),
        ("status", "r.status", ROOM_STATUSES),
    ),
    mapper=_room_dict,
    postprocess=_room_postprocess,
)


def _pool_before_move(
    store: Store, room: dict[str, object], kw: dict[str, object]
) -> Callable[[], None]:
    def pool_ready() -> None:
        if kw.get("status") == "open" and room["kind"] == POOL_ROOM_KIND:
            at = kw.get("at")
            day = timeutil.format_date(dc.moment(at if isinstance(at, str) else None, "at").date())
            require_pool_ready(store.conn, room, day)

    return pool_ready


update_room = updater(
    "room",
    get_room,
    (
        ("name", dc.clean_name),
        ("capacity", validation.bounded("capacity", MAX_ROOM_CAPACITY, 1)),
        ("notes", dc.clean_notes),
    ),
    ROOM_TRANSITIONS,
    "spa room",
    status_spec=(ROOM_STATUSES, ("closed", "maintenance", "retired"), "move a room to {status}"),
    before_move=_pool_before_move,
    extra_defaults={"at": None},
)


def require_open_room(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    """A room that may take a booking: exists and open.

    Pool readiness on the booking day is checked by the booking
    path, which knows the date; this is the status half.
    """
    room = get_room(conn, code)
    records.require_status(room, "open", "spa room", "room_not_open")
    return room


def room_capacity(room: dict[str, object]) -> int:
    """Exact guest capacity of one room record."""
    return num(room, "capacity")
