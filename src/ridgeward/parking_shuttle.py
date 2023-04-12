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
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.parking_common import (
    departures,
)
from ridgeward.parking_lots import get_lot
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


def create_route(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    origin: str,
    destination: str,
    status: str = "active",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "route code")
    display_name = dc.clean_name(name)
    clean_origin = validation.require_text(origin, "origin", max_length=160)
    clean_destination = validation.require_text(destination, "destination", max_length=160)
    clean_status = validation.require_choice(status, "status", ROUTE_STATUSES)
    with store.write_transaction():
        dc.create_coded(
            store,
            actor,
            table="shuttle_routes",
            entity="shuttle_route",
            label="shuttle route",
            duplicate_code="duplicate_route_code",
            code=clean_code,
            sql=(
                "INSERT INTO shuttle_routes(code, name, origin, destination, status, "
                "notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
            ),
            values=(
                clean_code,
                display_name,
                clean_origin,
                clean_destination,
                clean_status,
                dc.clean_notes(notes),
            ),
        )
    return get_route(store.conn, clean_code)


def list_routes(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    return records.filtered_rows(
        conn,
        _ROUTE_SELECT,
        _ROUTE_FIELDS,
        (("r.status", validation.optional_choice(status, "status", ROUTE_STATUSES)),),
        search_pattern=validation.search_pattern(search),
        search_columns=("r.code", "r.name"),
        order_by="r.code",
    )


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


def create_stop(
    store: Store,
    actor: str,
    *,
    code: str,
    route_code: str,
    name: str,
    sequence: int,
    minute_offset: int = 0,
    lot_code: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "stop code")
    clean_sequence = validation.require_int(
        sequence, "sequence", minimum=1, maximum=MAX_STOP_SEQUENCE
    )
    clean_offset = validation.require_int(
        minute_offset, "minute_offset", minimum=0, maximum=MAX_STOP_OFFSET_MINUTES
    )
    with store.write_transaction():
        route = get_route(store.conn, route_code)
        lot_pk = records.record_id(get_lot(store.conn, lot_code)) if lot_code else None
        _check_stop_position(store.conn, records.record_id(route), clean_sequence, clean_offset)
        dc.create_coded(
            store,
            actor,
            table="shuttle_stops",
            entity="shuttle_stop",
            label="shuttle stop",
            duplicate_code="duplicate_stop_code",
            code=clean_code,
            sql=(
                "INSERT INTO shuttle_stops(code, route_id, lot_id, name, sequence, "
                "minute_offset, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
            ),
            values=(
                clean_code,
                records.record_id(route),
                lot_pk,
                dc.clean_name(name),
                clean_sequence,
                clean_offset,
                dc.clean_notes(notes),
            ),
        )
    return get_stop(store.conn, clean_code)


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


def create_schedule(
    store: Store,
    actor: str,
    *,
    code: str,
    route_code: str,
    day_kind: str,
    first_minute: int,
    last_minute: int,
    headway_minutes: int,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "schedule code")
    clean_day_kind = validation.require_choice(day_kind, "day_kind", DAY_KINDS)
    first = validation.require_int(
        first_minute, "first_minute", minimum=0, maximum=MAX_MINUTE_OF_DAY
    )
    last = validation.require_int(last_minute, "last_minute", minimum=0, maximum=MAX_MINUTE_OF_DAY)
    headway = validation.require_int(
        headway_minutes,
        "headway_minutes",
        minimum=MIN_HEADWAY_MINUTES,
        maximum=MAX_HEADWAY_MINUTES,
    )
    if last <= first:
        raise ValidationError(
            f"last_minute {last} must be after first_minute {first}",
            code="invalid_schedule_window",
        )
    with store.write_transaction():
        route = get_route(store.conn, route_code)
        existing = store.conn.execute(
            "SELECT code, day_kind, first_minute, last_minute FROM shuttle_schedules "
            "WHERE route_id = ? AND first_minute < ? AND last_minute > ? ORDER BY code",
            (records.record_id(route), last, first),
        ).fetchall()
        for other in existing:
            if _day_kinds_clash(clean_day_kind, str(other["day_kind"])):
                raise ConflictError(
                    f"schedule window {first}-{last} overlaps {other['code']} "
                    f"({other['day_kind']} {other['first_minute']}-{other['last_minute']})",
                    code="schedule_overlap",
                )
        dc.create_coded(
            store,
            actor,
            table="shuttle_schedules",
            entity="shuttle_schedule",
            label="shuttle schedule",
            duplicate_code="duplicate_schedule_code",
            code=clean_code,
            sql=(
                "INSERT INTO shuttle_schedules(code, route_id, day_kind, first_minute, "
                "last_minute, headway_minutes, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
            ),
            values=(
                clean_code,
                records.record_id(route),
                clean_day_kind,
                first,
                last,
                headway,
                dc.clean_notes(notes),
            ),
        )
    return get_schedule(store.conn, clean_code)
