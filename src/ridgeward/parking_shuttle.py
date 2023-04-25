"""Shuttle routes, their stops, and headway schedules.

A route runs origin to destination; a suspended route takes no new
runs but keeps its stops and schedules for the day it reopens. Stops
are sequenced along the route with a minute offset from departure,
and offsets must rise with sequence, because a timetable whose
fourth stop precedes its third is a misprint, not a schedule. A
schedule is a headway over a minute-of-day window for one day kind;
windows that could both govern the same morning may not overlap.
"""

from __future__ import annotations

import sqlite3

from ridgeward import dining_common as dc
from ridgeward import records, validation
from ridgeward.declared_creates import creator
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.parking_common import (
    departures,
)
from ridgeward.parking_lots import get_lot
from ridgeward.register_lists import listing
from ridgeward.store import Store
from ridgeward.vocab_parking import (
    DAY_KINDS,
    MAX_HEADWAY_MINUTES,
    MAX_MINUTE_OF_DAY,
    MAX_STOP_OFFSET_MINUTES,
    MAX_STOP_SEQUENCE,
    MIN_HEADWAY_MINUTES,
    ROUTE_STATUSES,
)

_ROUTE_SELECT = (
    "SELECT r.*, "
    "(SELECT COUNT(*) FROM shuttle_stops s WHERE s.route_id = r.id) "
    "AS stops_count, "
    "(SELECT COUNT(*) FROM shuttle_schedules sc WHERE sc.route_id = r.id) "
    "AS schedules_count, "
    "(SELECT COUNT(*) FROM shuttle_runs ru WHERE ru.route_id = r.id) "
    "AS runs_count, "
    "(SELECT COUNT(*) FROM shuttle_runs ru WHERE ru.route_id = r.id "
    "AND ru.status = 'completed') AS runs_completed, "
    "(SELECT COALESCE(SUM(ru.boarded), 0) FROM shuttle_runs ru "
    "WHERE ru.route_id = r.id AND ru.status = 'completed') "
    "AS passengers_boarded "
    "FROM shuttle_routes r "
)
_ROUTE_FIELDS_TEXT = (
    "id code name origin destination status stops_count schedules_count "
    "runs_count runs_completed passengers_boarded notes"
)
_ROUTE_FIELDS: tuple[str, ...] = tuple(_ROUTE_FIELDS_TEXT.split())
_STOP_SELECT = (
    "SELECT s.*, r.code AS route_code, l.code AS lot_code "
    "FROM shuttle_stops s JOIN shuttle_routes r ON r.id = s.route_id "
    "LEFT JOIN parking_lots l ON l.id = s.lot_id "
)
_STOP_FIELDS_TEXT = "id code route_code lot_code name sequence minute_offset notes"
_STOP_FIELDS: tuple[str, ...] = tuple(_STOP_FIELDS_TEXT.split())
_SCHEDULE_SELECT = (
    "SELECT sc.*, r.code AS route_code FROM shuttle_schedules sc "
    "JOIN shuttle_routes r ON r.id = sc.route_id "
)
_SCHEDULE_FIELDS_TEXT = "id code route_code day_kind first_minute last_minute headway_minutes notes"
_SCHEDULE_FIELDS: tuple[str, ...] = tuple(_SCHEDULE_FIELDS_TEXT.split())


def get_route(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _ROUTE_SELECT + "WHERE r.code = ?", code, "shuttle route", "route_not_found"
    )
    return records.row_dict(row, _ROUTE_FIELDS)


create_route = creator(
    "shuttle_routes",
    "shuttle_route",
    "shuttle route",
    "duplicate_route_code",
    get_route,
    (
        ("code", validation.code_field("route code")),
        ("name", dc.clean_name),
        ("origin", validation.text("origin", 160)),
        ("destination", validation.text("destination", 160)),
        ("status", validation.choice("status", ROUTE_STATUSES), "active"),
        ("notes", dc.clean_notes, ""),
    ),
    "code name origin destination status notes",
)


list_routes = listing(_ROUTE_SELECT, _ROUTE_FIELDS, (("status", "r.status", ROUTE_STATUSES),))


def get_stop(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _STOP_SELECT + "WHERE s.code = ?", code, "shuttle stop", "stop_not_found"
    )
    return records.row_dict(row, _STOP_FIELDS)


def _check_stop_position(
    conn: sqlite3.Connection, route_pk: int, sequence: int, minute_offset: int
) -> None:
    clash = conn.execute(
        "SELECT code FROM shuttle_stops WHERE route_id = ? AND sequence = ?",
        (route_pk, sequence),
    ).fetchone()
    if clash is not None:
        raise ConflictError(
            f"stop sequence {sequence} is already held by {clash['code']}",
            code="duplicate_stop_sequence",
        )
    neighbours = conn.execute(
        "SELECT sequence, minute_offset FROM shuttle_stops WHERE route_id = ? "
        "AND ((sequence < ? AND minute_offset >= ?) "
        "OR (sequence > ? AND minute_offset <= ?)) ORDER BY sequence LIMIT 1",
        (route_pk, sequence, minute_offset, sequence, minute_offset),
    ).fetchone()
    if neighbours is not None:
        raise ConflictError(
            f"minute_offset {minute_offset} at sequence {sequence} does not rise "
            f"past sequence {neighbours['sequence']} at {neighbours['minute_offset']}",
            code="stop_offset_out_of_order",
        )


def _stop_prepare(store: Store, cleaned: dict[str, object]) -> None:
    route = get_route(store.conn, str(cleaned["route_code"]))
    lot_code = cleaned["lot_code"]
    cleaned["lot_id"] = records.record_id(get_lot(store.conn, str(lot_code))) if lot_code else None
    _check_stop_position(
        store.conn,
        records.record_id(route),
        int(str(cleaned["sequence"])),
        int(str(cleaned["minute_offset"])),
    )
    cleaned["route_id"] = records.record_id(route)


create_stop = creator(
    "shuttle_stops",
    "shuttle_stop",
    "shuttle stop",
    "duplicate_stop_code",
    get_stop,
    (
        ("code", validation.code_field("stop code")),
        ("sequence", validation.bounded("sequence", MAX_STOP_SEQUENCE, 1)),
        ("minute_offset", validation.bounded("minute_offset", MAX_STOP_OFFSET_MINUTES), 0),
        ("route_code", None),
        ("lot_code", None, None),
        ("name", dc.clean_name),
        ("notes", dc.clean_notes, ""),
    ),
    "code route_id lot_id name sequence minute_offset notes",
    prepare=_stop_prepare,
)


def list_stops(
    conn: sqlite3.Connection,
    *,
    route_code: str | None = None,
    lot_code: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    route_pk = records.record_id(get_route(conn, route_code)) if route_code else None
    lot_pk = records.record_id(get_lot(conn, lot_code)) if lot_code else None
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _STOP_SELECT + "WHERE (? IS NULL OR s.route_id = ?) AND (? IS NULL OR s.lot_id = ?) "
        "AND (? IS NULL OR s.code LIKE ? ESCAPE '\\' OR s.name LIKE ? ESCAPE '\\') "
        "ORDER BY r.code, s.sequence",
        (route_pk, route_pk, lot_pk, lot_pk, pattern, pattern, pattern),
    ).fetchall()
    return [records.row_dict(row, _STOP_FIELDS) for row in rows]


def _schedule_dict(row: sqlite3.Row) -> dict[str, object]:
    schedule = records.row_dict(row, _SCHEDULE_FIELDS)
    count, last_departure = departures(
        dc.num(schedule, "first_minute"),
        dc.num(schedule, "last_minute"),
        dc.num(schedule, "headway_minutes"),
    )
    schedule["departures"] = count
    schedule["last_departure_minute"] = last_departure
    schedule["window_minutes"] = dc.num(schedule, "last_minute") - dc.num(schedule, "first_minute")
    return schedule


def get_schedule(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _SCHEDULE_SELECT + "WHERE sc.code = ?", code, "shuttle schedule", "schedule_not_found"
    )
    return _schedule_dict(row)


def list_schedules(
    conn: sqlite3.Connection, *, route_code: str | None = None
) -> list[dict[str, object]]:
    """Schedules for the shuttle report and route detail composition."""
    route_pk = records.record_id(get_route(conn, route_code)) if route_code else None
    rows = conn.execute(
        _SCHEDULE_SELECT
        + "WHERE (? IS NULL OR sc.route_id = ?) ORDER BY r.code, sc.day_kind, sc.first_minute",
        (route_pk, route_pk),
    ).fetchall()
    return [_schedule_dict(row) for row in rows]


def _day_kinds_clash(first: str, second: str) -> bool:
    return first == second or "daily" in (first, second)


def _schedule_midcheck(cleaned: dict[str, object]) -> None:
    if int(str(cleaned["last_minute"])) <= int(str(cleaned["first_minute"])):
        raise ValidationError(
            f"last_minute {cleaned['last_minute']} must be after "
            f"first_minute {cleaned['first_minute']}",
            code="invalid_schedule_window",
        )


def _schedule_prepare(store: Store, cleaned: dict[str, object]) -> None:
    route = get_route(store.conn, str(cleaned["route_code"]))
    first = int(str(cleaned["first_minute"]))
    last = int(str(cleaned["last_minute"]))
    existing = store.conn.execute(
        "SELECT code, day_kind, first_minute, last_minute FROM shuttle_schedules "
        "WHERE route_id = ? AND first_minute < ? AND last_minute > ? ORDER BY code",
        (records.record_id(route), last, first),
    ).fetchall()
    for other in existing:
        if _day_kinds_clash(str(cleaned["day_kind"]), str(other["day_kind"])):
            raise ConflictError(
                f"schedule window {first}-{last} overlaps {other['code']} "
                f"({other['day_kind']} {other['first_minute']}-{other['last_minute']})",
                code="schedule_overlap",
            )
    cleaned["route_id"] = records.record_id(route)


create_schedule = creator(
    "shuttle_schedules",
    "shuttle_schedule",
    "shuttle schedule",
    "duplicate_schedule_code",
    get_schedule,
    (
        ("code", validation.code_field("schedule code")),
        ("day_kind", validation.choice("day_kind", DAY_KINDS)),
        ("first_minute", validation.bounded("first_minute", MAX_MINUTE_OF_DAY)),
        ("last_minute", validation.bounded("last_minute", MAX_MINUTE_OF_DAY)),
        (
            "headway_minutes",
            validation.bounded("headway_minutes", MAX_HEADWAY_MINUTES, MIN_HEADWAY_MINUTES),
        ),
        ("route_code", None),
        ("notes", dc.clean_notes, ""),
    ),
    "code route_id day_kind first_minute last_minute headway_minutes notes",
    midcheck=("headway_minutes", _schedule_midcheck),
    prepare=_schedule_prepare,
)
