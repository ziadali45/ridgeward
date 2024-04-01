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

from ridgeward import dining_common as dc
from ridgeward import records, validation
from ridgeward.declared_creates import creator
from ridgeward.errors import ConflictError
from ridgeward.parking_lots import get_lot
from ridgeward.register_lists import listing
from ridgeward.store import Store
from ridgeward.vocab_parking import (
    MAX_STOP_OFFSET_MINUTES,
    MAX_STOP_SEQUENCE,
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
_ROUTE_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code name origin destination status stops_count schedules_count "
    "runs_count runs_completed passengers_boarded notes"
)
_STOP_SELECT = (
    "SELECT s.*, r.code AS route_code, l.code AS lot_code "
    "FROM shuttle_stops s JOIN shuttle_routes r ON r.id = s.route_id "
    "LEFT JOIN parking_lots l ON l.id = s.lot_id "
)
_STOP_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code route_code lot_code name sequence minute_offset notes"
)


def get_route(conn: records.Connection, code: str) -> dict[str, object]:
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


def get_stop(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _STOP_SELECT + "WHERE s.code = ?", code, "shuttle stop", "stop_not_found"
    )
    return records.row_dict(row, _STOP_FIELDS)


def _check_stop_position(
    conn: records.Connection, route_pk: int, sequence: int, minute_offset: int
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
    conn: records.Connection,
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
