"""Kids club rooms: where a band of children spends the day.

A room sits in a zone, serves one age band, and holds at most
the band's capacity ceiling -- an infant room cannot be sized
like a junior room by typing a bigger number. Rooms start
``closed``; earning ``open`` and every other status move live
in ``kids_room_status``.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, validation
from ridgeward.declared_creates import creator, parent_prepare, updater
from ridgeward.errors import ConflictError
from ridgeward.register_lists import listing
from ridgeward.store import Store
from ridgeward.vocab_kids import AGE_BANDS, ROOM_STATUSES
from ridgeward.zones import get_zone, zone_id

_ROOM_SELECT = (
    "SELECT r.*, z.code AS zone_code, "
    "(SELECT COUNT(*) FROM kids_attendance a "
    "WHERE a.room_id = r.id AND a.status = 'present') AS present_children, "
    "(SELECT COUNT(*) FROM kids_enrolments e WHERE e.room_id = r.id "
    "AND e.status = 'enrolled') AS live_enrolments "
    "FROM kids_rooms r JOIN zones z ON z.id = r.zone_id "
)
_ROOM_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code name zone_code age_band capacity status status_reason "
    "present_children live_enrolments notes"
)


def _room_dict(row: records.Row) -> dict[str, object]:
    record = records.row_dict(row, _ROOM_FIELDS)
    _youngest, _oldest, ratio, ceiling = AGE_BANDS[str(record["age_band"])]
    record["ratio_children_per_carer"] = ratio
    record["max_capacity"] = ceiling
    return record


get_room = dc.mapped_getter(
    _ROOM_SELECT + "WHERE r.code = ?", "kids room", "room_not_found", _room_dict
)


def _clean_capacity(capacity: int, age_band: str) -> int:
    ceiling = AGE_BANDS[age_band][3]
    return validation.require_int(capacity, "capacity", minimum=1, maximum=ceiling)


def _room_midcheck(cleaned: dict[str, object]) -> None:
    cleaned["capacity"] = _clean_capacity(int(str(cleaned["capacity"])), str(cleaned["age_band"]))


create_room = creator(
    "kids_rooms",
    "kids_room",
    "kids room",
    "duplicate_room_code",
    get_room,
    (
        ("code", validation.code_field("room code")),
        ("age_band", lambda v: validation.require_choice(v, "age_band", tuple(AGE_BANDS))),
        ("capacity", None),
        ("name", dc.clean_name),
        ("zone_code", None),
        ("notes", dc.clean_notes, ""),
    ),
    "code name zone_id age_band capacity status notes",
    literals={"status": "closed"},
    midcheck=("capacity", _room_midcheck),
    prepare=parent_prepare(get_zone, "zone_code", "zone_id"),
)


list_rooms = listing(
    _ROOM_SELECT,
    _ROOM_FIELDS,
    (
        ("zone_code", "r.zone_id", lambda conn, v: zone_id(conn, str(v)) if v else None),
        ("age_band", "r.age_band", tuple(AGE_BANDS)),
        ("status", "r.status", ROOM_STATUSES),
    ),
    mapper=_room_dict,
)


def _peak_enrolled(conn: records.Connection, room_pk: int) -> int:
    """Most live enrolments booked into the room on any one day."""
    row = conn.execute(
        "SELECT COALESCE(MAX(n), 0) AS peak FROM ("
        "SELECT COUNT(*) AS n FROM kids_enrolments "
        "WHERE room_id = ? AND status = 'enrolled' GROUP BY session_date)",
        (room_pk,),
    ).fetchone()
    return int(row["peak"])


def _room_guard(
    store: Store, room: dict[str, object], updates: dict[str, object], _kw: dict[str, object]
) -> None:
    if "capacity" in updates:
        _clean_capacity(int(str(updates["capacity"])), str(room["age_band"]))
        peak = _peak_enrolled(store.conn, int(str(room["id"])))
        if int(str(updates["capacity"])) < peak:
            raise ConflictError(
                f"room {room['code']} already has {peak} children enrolled on its "
                f"fullest day; capacity cannot shrink below that",
                code="capacity_below_enrolled",
            )


update_room = updater(
    "kids_rooms",
    "kids_room",
    get_room,
    (
        ("name", dc.clean_name),
        ("capacity", validation.bounded("capacity", 10_000, 1)),
        ("notes", dc.clean_notes),
    ),
    guard=_room_guard,
)


require_open_room = records.status_guard(get_room, "open", "room", "room_not_open")


def require_bookable_room(conn: records.Connection, code: str) -> dict[str, object]:
    """A room that may take an enrolment: not in maintenance."""
    room = get_room(conn, code)
    if room["status"] == "maintenance":
        raise ConflictError(
            f"room {room['code']} is in maintenance and takes no enrolments",
            code="room_in_maintenance",
        )
    return room
