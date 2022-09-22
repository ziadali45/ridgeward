"""Shuttle runs: one vehicle, one driver, one scheduled window.

A run binds an active member as driver and a vehicle code to a
route window; neither the driver nor the vehicle may hold two runs
whose windows overlap, wherever on the mountain they are. Finishing
a run records actual times, boarded and alighted passengers, and a
signed delay in whole minutes -- negative is early, and the report
decides what counts as late. Cancelling is a finish with no actual
times and no passengers, kept as history rather than deleted.
"""

from __future__ import annotations

import sqlite3

from ridgeward import members, records, snowmaking_common, timeutil, validation
from ridgeward.errors import ConflictError, StateTransitionError, ValidationError
from ridgeward.parking_common import clean_notes, create_coded, num, window_params
from ridgeward.parking_shuttle import get_route
from ridgeward.store import Store
from ridgeward.vocab_parking import MAX_BOARDED, MAX_RUN_HOURS, MAX_RUN_SEATS, RUN_STATUSES

_RUN_SELECT = (
    "SELECT ru.*, r.code AS route_code, m.code AS driver_code, "
    "m.name AS driver_name FROM shuttle_runs ru "
    "JOIN shuttle_routes r ON r.id = ru.route_id "
    "JOIN members m ON m.id = ru.driver_member_id "
)
_RUN_FIELDS_TEXT = (
    "id code route_code driver_code driver_name vehicle_code "
    "scheduled_start scheduled_end actual_start actual_end status seats "
    "boarded alighted delay_minutes notes"
)
_RUN_FIELDS: tuple[str, ...] = tuple(_RUN_FIELDS_TEXT.split())


def _run_dict(row: sqlite3.Row) -> dict[str, object]:
    run = records.row_dict(row, _RUN_FIELDS)
    start = timeutil.parse_stored_datetime(str(run["scheduled_start"]))
    end = timeutil.parse_stored_datetime(str(run["scheduled_end"]))
    run["scheduled_minutes"] = int((end - start).total_seconds()) // 60
    if run["actual_start"] and run["actual_end"]:
        actual_start = timeutil.parse_stored_datetime(str(run["actual_start"]))
        actual_end = timeutil.parse_stored_datetime(str(run["actual_end"]))
        run["actual_minutes"] = int((actual_end - actual_start).total_seconds()) // 60
    else:
        run["actual_minutes"] = None
    run["passengers_aboard_end"] = num(run, "boarded") - num(run, "alighted")
    return run


def get_run(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _RUN_SELECT + "WHERE ru.code = ?", code, "shuttle run", "run_not_found"
    )
    return _run_dict(row)


def _check_overlap(
    conn: sqlite3.Connection,
    *,
    driver_pk: int,
    vehicle_code: str,
    start_text: str,
    end_text: str,
) -> None:
    clash = conn.execute(
        "SELECT code, driver_member_id, vehicle_code FROM shuttle_runs "
        "WHERE status != 'cancelled' AND scheduled_start < ? AND scheduled_end > ? "
        "AND (driver_member_id = ? OR vehicle_code = ?) ORDER BY code LIMIT 1",
        (end_text, start_text, driver_pk, vehicle_code),
    ).fetchone()
    if clash is not None:
        who = "driver" if int(clash["driver_member_id"]) == driver_pk else "vehicle"
        raise ConflictError(
            f"{who} already holds run {clash['code']} overlapping this window",
            code="run_overlap",
        )


def create_run(
    store: Store,
    actor: str,
    *,
    code: str,
    route_code: str,
    driver_code: str,
    vehicle_code: str,
    scheduled_start: str,
    scheduled_end: str,
    seats: int,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "run code")
    clean_vehicle = validation.require_code(vehicle_code, "vehicle_code")
    clean_seats = validation.require_int(seats, "seats", minimum=1, maximum=MAX_RUN_SEATS)
    start, end, _minutes = snowmaking_common.interval(
        scheduled_start,
        scheduled_end,
        start_field="scheduled_start",
        end_field="scheduled_end",
        max_hours=MAX_RUN_HOURS,
    )
    start_text = timeutil.format_datetime(start)
    end_text = timeutil.format_datetime(end)
    with store.write_transaction():
        route = get_route(store.conn, route_code)
        if route["status"] != "active":
            raise ConflictError(
                f"route {route['code']} is {route['status']} and takes no runs",
                code="route_suspended",
            )
        driver_pk = members.active_member_id(store.conn, driver_code, "driver")
        _check_overlap(
            store.conn,
            driver_pk=driver_pk,
            vehicle_code=clean_vehicle,
            start_text=start_text,
            end_text=end_text,
        )
        create_coded(
            store,
            actor,
            table="shuttle_runs",
            entity="shuttle_run",
            label="shuttle run",
            duplicate_code="duplicate_run_code",
            code=clean_code,
            sql=(
                "INSERT INTO shuttle_runs(code, route_id, driver_member_id, "
                "vehicle_code, scheduled_start, scheduled_end, status, seats, "
                "notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 'scheduled', ?, ?, ?, ?)"
            ),
            values=(
                clean_code,
                records.record_id(route),
                driver_pk,
                clean_vehicle,
                start_text,
                end_text,
                clean_seats,
                clean_notes(notes),
            ),
        )
    return get_run(store.conn, clean_code)


def list_runs(
    conn: sqlite3.Connection,
    *,
    route_code: str | None = None,
    driver_code: str | None = None,
    status: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", RUN_STATUSES)
    route_pk = records.record_id(get_route(conn, route_code)) if route_code else None
    driver_pk = members.member_id(conn, driver_code) if driver_code else None
    rows = conn.execute(
        _RUN_SELECT + "WHERE (? IS NULL OR ru.route_id = ?) "
        "AND (? IS NULL OR ru.driver_member_id = ?) "
        "AND (? IS NULL OR ru.status = ?) "
        "AND (? IS NULL OR date(ru.scheduled_start) >= ?) "
        "AND (? IS NULL OR date(ru.scheduled_start) <= ?) "
        "ORDER BY ru.scheduled_start, ru.code",
        window_params((route_pk, driver_pk, clean_status), from_on, to_on),
    ).fetchall()
    return [_run_dict(row) for row in rows]


def complete_run(
    store: Store,
    actor: str,
    code: str,
    *,
    actual_start: str | None = None,
    actual_end: str | None = None,
    boarded: int = 0,
    alighted: int = 0,
    cancelled: bool = False,
) -> dict[str, object]:
    """Finish a scheduled run, completed with counts or cancelled.

    Boarded may exceed seats over a route with turnover, but nobody
    alights who never boarded. Delay is signed whole minutes from
    the scheduled departure, so an early bus and a late bus never
    average into a punctual one without the report seeing both.
    """
    clean_boarded = validation.require_int(boarded, "boarded", minimum=0, maximum=MAX_BOARDED)
    clean_alighted = validation.require_int(alighted, "alighted", minimum=0, maximum=MAX_BOARDED)
    if clean_alighted > clean_boarded:
        raise ValidationError(
            f"alighted {clean_alighted} exceeds boarded {clean_boarded}",
            code="alighted_exceeds_boarded",
        )
    if cancelled and (clean_boarded or clean_alighted):
        raise ValidationError(
            "a cancelled run carries no passengers", code="cancelled_run_passengers"
        )
    actual: tuple[str | None, str | None, int] = (None, None, 0)
    if not cancelled:
        start, end, _minutes = snowmaking_common.interval(
            actual_start,
            actual_end,
            start_field="actual_start",
            end_field="actual_end",
            max_hours=MAX_RUN_HOURS,
        )
        actual = (timeutil.format_datetime(start), timeutil.format_datetime(end), 0)
    with store.write_transaction():
        run = get_run(store.conn, code)
        if run["status"] != "scheduled":
            raise StateTransitionError(
                f"shuttle run {run['code']} is {run['status']}, not scheduled"
            )
        delay = 0
        if actual[0] is not None:
            scheduled = timeutil.parse_stored_datetime(str(run["scheduled_start"]))
            departed = timeutil.parse_stored_datetime(actual[0])
            delay = int((departed - scheduled).total_seconds()) // 60
        new_status = "cancelled" if cancelled else "completed"
        store.conn.execute(
            "UPDATE shuttle_runs SET status = ?, actual_start = ?, actual_end = ?, "
            "boarded = ?, alighted = ?, delay_minutes = ?, updated_at = ? WHERE id = ?",
            (
                new_status,
                actual[0],
                actual[1],
                clean_boarded,
                clean_alighted,
                delay,
                timeutil.now_stamp(),
                run["id"],
            ),
        )
        store.audit(
            actor,
            "complete" if not cancelled else "cancel",
            "shuttle_run",
            records.record_id(run),
            {
                "code": run["code"],
                "boarded": clean_boarded,
                "alighted": clean_alighted,
                "delay_minutes": delay,
            },
        )
    return get_run(store.conn, code)
