"""Kids club rooms: where a band of children spends the day.

A room sits in a zone, serves one age band, and holds at most
the band's capacity ceiling -- an infant room cannot be sized
like a junior room by typing a bigger number. Rooms start
``closed``; ``open`` is earned, never asserted: carers signed in
that day must ratio-cover the children enrolled that day, with a
lead among them. A room with children still present cannot close
or go to maintenance under them.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation, zones
from ridgeward.errors import ConflictError
from ridgeward.kids_common import (
    apply_updates,
    audit_status,
    clean_name,
    clean_notes,
    create_coded,
    enrolled_children,
    mapped_getter,
    present_children,
    require_ratio,
    require_reason,
)
from ridgeward.store import Store
from ridgeward.vocab_kids import AGE_BANDS, ROOM_STATUSES, ROOM_TRANSITIONS

_ROOM_SELECT = (
    "SELECT r.*, z.code AS zone_code, "
    "(SELECT COUNT(*) FROM kids_attendance a "
    "WHERE a.room_id = r.id AND a.status = 'present') AS present_children, "
    "(SELECT COUNT(*) FROM kids_enrolments e WHERE e.room_id = r.id "
    "AND e.status = 'enrolled' AND e.session_date >= date('now')) AS live_enrolments "
    "FROM kids_rooms r JOIN zones z ON z.id = r.zone_id "
)
_ROOM_FIELDS_TEXT = (
    "id code name zone_code age_band capacity status status_reason "
    "present_children live_enrolments notes"
)
_ROOM_FIELDS: tuple[str, ...] = tuple(_ROOM_FIELDS_TEXT.split())


def _room_dict(row: sqlite3.Row) -> dict[str, object]:
    record = records.row_dict(row, _ROOM_FIELDS)
    _youngest, _oldest, ratio, ceiling = AGE_BANDS[str(record["age_band"])]
    record["ratio_children_per_carer"] = ratio
    record["max_capacity"] = ceiling
    return record


get_room = mapped_getter(
    _ROOM_SELECT + "WHERE r.code = ?", "kids room", "room_not_found", _room_dict
)


def _clean_capacity(capacity: int, age_band: str) -> int:
    ceiling = AGE_BANDS[age_band][3]
    return validation.require_int(capacity, "capacity", minimum=1, maximum=ceiling)


def create_room(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    zone_code: str,
    age_band: str,
    capacity: int,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "room code")
    band = validation.require_choice(age_band, "age_band", tuple(AGE_BANDS))
    clean_capacity = _clean_capacity(capacity, band)
    with store.write_transaction():
        zone = zones.get_zone(store.conn, zone_code)
        create_coded(
            store,
            actor,
            table="kids_rooms",
            entity="kids_room",
            label="kids room",
            duplicate_code="duplicate_room_code",
            code=clean_code,
            sql=(
                "INSERT INTO kids_rooms(code, name, zone_id, age_band, capacity, "
                "status, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, 'closed', ?, ?, ?)"
            ),
            values=(
                clean_code,
                clean_name(name),
                zone["id"],
                band,
                clean_capacity,
                clean_notes(notes),
            ),
        )
    return get_room(store.conn, clean_code)


def list_rooms(
    conn: sqlite3.Connection,
    *,
    zone_code: str | None = None,
    age_band: str | None = None,
    status: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    zone_filter = zones.zone_id(conn, zone_code) if zone_code else None
    return records.filtered_rows(
        conn,
        _ROOM_SELECT,
        _ROOM_FIELDS,
        (
            ("r.zone_id", zone_filter),
            ("r.age_band", validation.optional_choice(age_band, "age_band", tuple(AGE_BANDS))),
            ("r.status", validation.optional_choice(status, "status", ROOM_STATUSES)),
        ),
        search_pattern=validation.search_pattern(search),
        search_columns=("r.code", "r.name"),
        order_by="r.code",
        mapper=_room_dict,
    )


def _peak_enrolled(conn: sqlite3.Connection, room_pk: int) -> int:
    """Most live enrolments booked into the room on any one day."""
    row = conn.execute(
        "SELECT COALESCE(MAX(n), 0) AS peak FROM ("
        "SELECT COUNT(*) AS n FROM kids_enrolments "
        "WHERE room_id = ? AND status = 'enrolled' GROUP BY session_date)",
        (room_pk,),
    ).fetchone()
    return int(row["peak"])


def update_room(
    store: Store,
    actor: str,
    room_code: str,
    *,
    name: str | None = None,
    capacity: int | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Rename or resize a room; band and zone are identity.

    Capacity stays inside the band ceiling and never shrinks
    below the fullest day already enrolled, so a resize cannot
    strand a booked child outside the room.
    """
    updates = validation.collect_updates(
        ("name", name, clean_name),
        ("capacity", capacity, validation.bounded("capacity", 10_000, 1)),
        ("notes", notes, clean_notes),
    )
    with store.write_transaction():
        room = get_room(store.conn, room_code)
        if "capacity" in updates:
            _clean_capacity(int(str(updates["capacity"])), str(room["age_band"]))
            peak = _peak_enrolled(store.conn, int(str(room["id"])))
            if int(str(updates["capacity"])) < peak:
                raise ConflictError(
                    f"room {room['code']} already has {peak} children enrolled on its "
                    f"fullest day; capacity cannot shrink below that",
                    code="capacity_below_enrolled",
                )
        apply_updates(
            store,
            actor,
            table="kids_rooms",
            entity="kids_room",
            record=room,
            updates=updates,
        )
    return get_room(store.conn, room_code)


def set_room_status(
    store: Store,
    actor: str,
    room_code: str,
    status: str,
    *,
    reason: str | None = None,
    on: str | None = None,
) -> dict[str, object]:
    """Open earned, close or maintain only over an empty room.

    Opening checks the duty day (``on``, default today): carers
    present must ratio-cover that day's enrolled children with a
    lead among them, and at least one carer must be present even
    with nobody enrolled yet, because an open room is a staffed
    room. Maintenance states its reason.
    """
    clean_status = validation.require_choice(status, "status", ROOM_STATUSES)
    day = timeutil.parse_date(on, "on") if on else timeutil.today_utc()
    clean_reason = (
        require_reason(reason, "put a room into maintenance")
        if clean_status == "maintenance"
        else validation.optional_text(reason, "reason", max_length=300)
    )
    with store.write_transaction():
        room = get_room(store.conn, room_code)
        records.require_status_change(room, clean_status, "kids room")
        records.require_transition(
            ROOM_TRANSITIONS, str(room["status"]), clean_status, "kids room", str(room["code"])
        )
        if clean_status == "open":
            day_text = timeutil.format_date(day)
            children = enrolled_children(store.conn, int(str(room["id"])), day_text)
            require_ratio(
                store.conn, room=room, day_text=day_text, children=children, action="open"
            )
        elif present_children(store.conn, int(str(room["id"]))) > 0:
            raise ConflictError(
                f"room {room['code']} still has children present and cannot move to {clean_status}",
                code="room_occupied",
            )
        audit_status(
            store,
            actor,
            record=room,
            table="kids_rooms",
            entity="kids_room",
            status=clean_status,
            reason=clean_reason,
            extra={"on": timeutil.format_date(day)} if clean_status == "open" else None,
        )
    return get_room(store.conn, room_code)


def require_open_room(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    """A room that may take a check-in: exists and open."""
    room = get_room(conn, code)
    if room["status"] != "open":
        raise ConflictError(
            f"room {room['code']} is {room['status']}, not open",
            code="room_not_open",
        )
    return room


def require_bookable_room(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    """A room that may take an enrolment: not in maintenance."""
    room = get_room(conn, code)
    if room["status"] == "maintenance":
        raise ConflictError(
            f"room {room['code']} is in maintenance and takes no enrolments",
            code="room_in_maintenance",
        )
    return room
