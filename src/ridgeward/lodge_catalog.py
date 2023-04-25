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

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.lodge_common import (
    creator,
    updater,
)
from ridgeward.register_lists import listing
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
_PROPERTY_FIELDS_TEXT = (
    "id code name kind status status_reason room_types rooms rooms_ready "
    "rooms_occupied live_reservations notes"
)
_PROPERTY_FIELDS = tuple(_PROPERTY_FIELDS_TEXT.split())
get_property = dc.mapped_getter(
    _PROPERTY_SELECT + "WHERE p.code = ?",
    "lodge property",
    "property_not_found",
    lambda row: records.row_dict(row, _PROPERTY_FIELDS),
)


create_property = creator(
    "property",
    get_property,
    (
        ("code", validation.code_field("property code")),
        ("name", dc.clean_name),
        ("kind", validation.choice("kind", PROPERTY_KINDS)),
        ("notes", dc.clean_notes, ""),
    ),
    "code name kind status notes",
    literals={"status": "open"},
)


list_properties = listing(
    _PROPERTY_SELECT,
    _PROPERTY_FIELDS,
    (("kind", "p.kind", PROPERTY_KINDS), ("status", "p.status", PROPERTY_STATUSES)),
)


update_property = updater(
    "property",
    get_property,
    (("name", dc.clean_name), ("notes", dc.clean_notes)),
    PROPERTY_TRANSITIONS,
    "lodge property",
    status_spec=(
        PROPERTY_STATUSES,
        ("closed", "maintenance", "retired"),
        "move a property to {status}",
    ),
)


def require_open_property(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    """A property that may sell stays: exists and open."""
    prop = get_property(conn, code)
    records.require_status(prop, "open", "lodge property", "property_not_open")
    return prop


_ROOM_TYPE_SELECT = (
    "SELECT t.*, p.code AS property_code, "
    "(SELECT COUNT(*) FROM lodge_rooms r WHERE r.room_type_id = t.id "
    "AND r.status != 'retired') AS rooms, "
    "(SELECT COUNT(*) FROM lodge_rooms r WHERE r.room_type_id = t.id "
    "AND r.status = 'ready') AS rooms_ready, "
    "(SELECT COUNT(*) FROM lodge_rate_seasons s WHERE s.room_type_id = t.id) AS seasons, "
    "(SELECT COUNT(*) FROM lodge_reservations v WHERE v.room_type_id = t.id "
    "AND v.status IN ('held', 'confirmed', 'checked_in')) AS live_reservations, "
    "(SELECT COALESCE(SUM(v.room_total_cents), 0) FROM lodge_reservations v "
    "WHERE v.room_type_id = t.id AND v.status != 'cancelled') AS booked_cents "
    "FROM lodge_room_types t JOIN lodge_properties p ON p.id = t.property_id "
)
_ROOM_TYPE_FIELDS_TEXT = (
    "id code property_code name capacity base_rate_cents bed_kind status "
    "status_reason rooms rooms_ready seasons live_reservations booked_cents notes"
)
_ROOM_TYPE_FIELDS = tuple(_ROOM_TYPE_FIELDS_TEXT.split())
get_room_type = dc.mapped_getter(
    _ROOM_TYPE_SELECT + "WHERE t.code = ?",
    "lodge room type",
    "room_type_not_found",
    lambda row: records.row_dict(row, _ROOM_TYPE_FIELDS),
)


def _room_type_prepare(store: Store, cleaned: dict[str, object]) -> None:
    prop = require_open_property(store.conn, str(cleaned["property_code"]))
    cleaned["property_id"] = records.record_id(prop)


create_room_type = creator(
    "room_type",
    get_room_type,
    (
        ("code", validation.code_field("room type code")),
        ("capacity", validation.bounded("capacity", MAX_ROOM_TYPE_CAPACITY, 1)),
        ("base_rate_cents", validation.bounded("base_rate_cents", MAX_BASE_RATE_CENTS, 1)),
        ("bed_kind", validation.choice("bed_kind", BED_KINDS)),
        ("property_code", None),
        ("name", dc.clean_name),
        ("notes", dc.clean_notes, ""),
    ),
    "code property_id name capacity base_rate_cents bed_kind status notes",
    literals={"status": "active"},
    prepare=_room_type_prepare,
)


list_room_types = listing(
    _ROOM_TYPE_SELECT,
    _ROOM_TYPE_FIELDS,
    (
        (
            "property_code",
            "t.property_id",
            lambda conn, v: records.record_id(get_property(conn, str(v))) if v else None,
        ),
        ("bed_kind", "t.bed_kind", BED_KINDS),
        ("status", "t.status", ROOM_TYPE_STATUSES),
    ),
)


def _room_type_guard(
    _store: Store,
    room_type: dict[str, object],
    _updates: dict[str, object],
    kw: dict[str, object],
) -> None:
    if kw["status"] == "active" and room_type["status"] == "retired":
        raise ConflictError(
            f"lodge room type {room_type['code']} is retired and cannot reactivate",
            code="invalid_state_transition",
        )


update_room_type = updater(
    "room_type",
    get_room_type,
    (
        ("name", dc.clean_name),
        ("capacity", validation.bounded("capacity", MAX_ROOM_TYPE_CAPACITY, 1)),
        ("base_rate_cents", validation.bounded("base_rate_cents", MAX_BASE_RATE_CENTS, 1)),
        ("notes", dc.clean_notes),
    ),
    {"active": ("retired",), "retired": ()},
    "lodge room type",
    status_spec=(ROOM_TYPE_STATUSES, ("retired",), "retire a room type"),
    guard=_room_type_guard,
)


def require_active_room_type(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    """A room type that may sell stays: exists and active."""
    room_type = get_room_type(conn, code)
    records.require_status(room_type, "active", "lodge room type", "room_type_not_active")
    return room_type


_SEASON_SELECT = (
    "SELECT s.*, t.code AS room_type_code, "
    "CAST(julianday(s.ends_on) - julianday(s.starts_on) + 1 AS INTEGER) AS days "
    "FROM lodge_rate_seasons s JOIN lodge_room_types t ON t.id = s.room_type_id "
)
_SEASON_FIELDS_TEXT = "id code room_type_code name starts_on ends_on days multiplier_bps notes"
_SEASON_FIELDS = tuple(_SEASON_FIELDS_TEXT.split())


def _season_dict(row: sqlite3.Row) -> dict[str, object]:
    season = records.row_dict(row, _SEASON_FIELDS)
    bps = int(str(season["multiplier_bps"]))
    season["multiplier_pct_x10"] = bps // 10
    return season


get_season = dc.mapped_getter(
    _SEASON_SELECT + "WHERE s.code = ?", "lodge rate season", "season_not_found", _season_dict
)


def _season_midcheck(cleaned: dict[str, object]) -> None:
    starts = timeutil.parse_date(str(cleaned["starts_on"]), "starts_on")
    ends = timeutil.parse_date(str(cleaned["ends_on"]), "ends_on")
    if ends < starts:
        raise ValidationError("ends_on must not be before starts_on", code="invalid_interval")
    if (ends - starts).days + 1 > MAX_SEASON_DAYS:
        raise ValidationError(
            f"a season spans at most {MAX_SEASON_DAYS} days", code="interval_too_long"
        )


def _season_prepare(store: Store, cleaned: dict[str, object]) -> None:
    room_type = require_active_room_type(store.conn, str(cleaned["room_type_code"]))
    clash = store.conn.execute(
        "SELECT code, starts_on, ends_on FROM lodge_rate_seasons "
        "WHERE room_type_id = ? AND starts_on <= ? AND ends_on >= ? ORDER BY starts_on",
        (records.record_id(room_type), cleaned["ends_on"], cleaned["starts_on"]),
    ).fetchone()
    if clash is not None:
        raise ConflictError(
            f"season {clash['code']} already covers {clash['starts_on']} to "
            f"{clash['ends_on']} for room type {cleaned['room_type_code']}",
            code="season_overlap",
        )
    cleaned["room_type_id"] = records.record_id(room_type)
    cleaned["_base_rate_cents"] = room_type["base_rate_cents"]


def _season_view(store: Store, cleaned: dict[str, object]) -> dict[str, object]:
    season = get_season(store.conn, str(cleaned["code"]))
    season["example_night_cents"] = (
        int(str(cleaned["_base_rate_cents"])) * int(str(cleaned["multiplier_bps"])) + 5_000
    ) // 10_000
    return season


create_season = creator(
    "season",
    get_season,
    (
        ("code", validation.code_field("season code")),
        ("starts_on", lambda v: timeutil.format_date(timeutil.parse_date(v, "starts_on"))),
        ("ends_on", lambda v: timeutil.format_date(timeutil.parse_date(v, "ends_on"))),
        (
            "multiplier_bps",
            validation.bounded("multiplier_bps", MAX_MULTIPLIER_BPS, MIN_MULTIPLIER_BPS),
        ),
        ("room_type_code", None),
        ("name", dc.clean_name),
        ("notes", dc.clean_notes, ""),
    ),
    "code room_type_id name starts_on ends_on multiplier_bps notes",
    midcheck=("ends_on", _season_midcheck),
    prepare=_season_prepare,
    view=_season_view,
)


def list_seasons(
    conn: sqlite3.Connection,
    *,
    room_type_code: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    """Seasons overlapping an optional window, earliest first."""
    type_pk = records.record_id(get_room_type(conn, room_type_code)) if room_type_code else None
    first = timeutil.parse_date(from_on, "from_on") if from_on else None
    last = timeutil.parse_date(to_on, "to_on") if to_on else None
    if first is not None and last is not None and last < first:
        raise ValidationError("to_on must not be before from_on", code="invalid_interval")
    rows = conn.execute(
        _SEASON_SELECT + "WHERE (? IS NULL OR s.room_type_id = ?) "
        "AND (? IS NULL OR s.ends_on >= ?) AND (? IS NULL OR s.starts_on <= ?) "
        "ORDER BY s.starts_on, s.code",
        (
            type_pk,
            type_pk,
            timeutil.format_date(first) if first else None,
            timeutil.format_date(first) if first else None,
            timeutil.format_date(last) if last else None,
            timeutil.format_date(last) if last else None,
        ),
    ).fetchall()
    return [_season_dict(row) for row in rows]


def season_covering(
    conn: sqlite3.Connection, room_type_pk: int, night: str
) -> dict[str, object] | None:
    """The season pricing one night of a room type, if any."""
    row = conn.execute(
        _SEASON_SELECT + "WHERE s.room_type_id = ? AND s.starts_on <= ? AND s.ends_on >= ?",
        (room_type_pk, night, night),
    ).fetchone()
    return _season_dict(row) if row is not None else None


def season_span_days(starts_on: str, ends_on: str) -> int:
    """Inclusive days in a stored season window."""
    start = timeutil.parse_stored_date(starts_on)
    return (timeutil.parse_stored_date(ends_on) - start + timedelta(days=1)).days
