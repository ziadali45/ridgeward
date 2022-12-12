"""Recurring service schedules for the fleet workshop.

A schedule binds one vehicle to one service kind with an interval
in exact engine hours, exact kilometres, or both; whichever meter
reaches its boundary first makes the service due. The baseline is
the meter reading at the last completion, so due state is always
derived from the register meters -- recording a reading can move
a schedule from ok to due soon to overdue without anyone editing
the schedule. Completing a service advances the baseline to the
completion meters and books the exact-cent cost as a completion
row the cost report sums.
"""

from __future__ import annotations

import sqlite3

from ridgeward import fleet_common as fc
from ridgeward import records, timeutil, validation, vocab_fleet
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_SELECT = (
    "SELECT s.*, v.code AS vehicle_code, v.odometer_km AS vehicle_km, "
    "v.engine_hours AS vehicle_hours FROM fleet_service_schedules s "
    "JOIN vehicles v ON v.id = s.vehicle_id "
)
_FIELDS = tuple(
    "id code vehicle_code kind interval_hours interval_km last_hours "
    "last_km last_on status notes".split()
)


def _view(row: sqlite3.Row) -> dict[str, object]:
    entry = records.row_dict(row, _FIELDS)
    next_hours = (
        int(row["last_hours"]) + int(row["interval_hours"])
        if row["interval_hours"] is not None
        else None
    )
    next_km = (
        int(row["last_km"]) + int(row["interval_km"]) if row["interval_km"] is not None else None
    )
    remaining_hours = next_hours - int(row["vehicle_hours"]) if next_hours is not None else None
    remaining_km = next_km - int(row["vehicle_km"]) if next_km is not None else None
    overdue = (remaining_hours is not None and remaining_hours <= 0) or (
        remaining_km is not None and remaining_km <= 0
    )
    due_soon = not overdue and (
        (remaining_hours is not None and remaining_hours <= vocab_fleet.SERVICE_DUE_SOON_HOURS)
        or (remaining_km is not None and remaining_km <= vocab_fleet.SERVICE_DUE_SOON_KM)
    )
    entry.update(
        next_due_hours=next_hours,
        next_due_km=next_km,
        remaining_hours=remaining_hours,
        remaining_km=remaining_km,
        state="overdue" if overdue else "due_soon" if due_soon else "ok",
    )
    return entry


get_schedule = records.code_getter(
    _SELECT + "WHERE s.code = ?", _FIELDS, "service schedule", "service_schedule_not_found"
)


def _schedule_view(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _SELECT + "WHERE s.code = ?", code, "service schedule", "service_schedule_not_found"
    )
    return _view(row)


def create_schedule(
    store: Store,
    actor: str,
    *,
    code: str,
    vehicle_code: str,
    kind: str,
    interval_hours: int | None = None,
    interval_km: int | None = None,
    last_hours: int | None = None,
    last_km: int | None = None,
    last_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "service schedule code")
    clean_kind = validation.require_choice(kind, "kind", vocab_fleet.SERVICE_KINDS)
    clean_interval_hours = validation.optional_int(
        interval_hours, "interval_hours", minimum=1, maximum=vocab_fleet.MAX_INTERVAL_HOURS
    )
    clean_interval_km = validation.optional_int(
        interval_km, "interval_km", minimum=1, maximum=vocab_fleet.MAX_INTERVAL_KM
    )
    if clean_interval_hours is None and clean_interval_km is None:
        raise ValidationError(
            "a service schedule needs --interval-hours, --interval-km, or both",
            code="service_interval_required",
        )
    clean_last_on = (
        timeutil.format_date(fc.clean_day(last_on, "last_on")) if last_on else None
    )
    clean_notes = validation.optional_text(notes, "notes")
    with store.write_transaction():
        vehicle = fc.workshop_vehicle(store.conn, vehicle_code, "new service schedules")
        base_km, base_hours = _baseline(vehicle, last_km, last_hours)
        duplicate = store.conn.execute(
            "SELECT code FROM fleet_service_schedules WHERE vehicle_id = ? AND kind = ? "
            "AND status = 'active'",
            (vehicle["id"], clean_kind),
        ).fetchone()
        if duplicate is not None:
            raise ConflictError(
                f"vehicle {vehicle['code']} already has active {clean_kind} "
                f"schedule {duplicate['code']}",
                code="duplicate_service_schedule",
            )
        records.ensure_code_available(
            store.conn,
            "fleet_service_schedules",
            clean_code,
            label="service schedule",
            error_code="duplicate_service_schedule_code",
        )
        stamp = timeutil.now_stamp()
        store.insert_audited(
            actor,
            "create",
            "fleet_service_schedule",
            "INSERT INTO fleet_service_schedules(code, vehicle_id, kind, interval_hours, "
            "interval_km, last_hours, last_km, last_on, status, notes, created_at, "
            "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)",
            (
                clean_code,
                vehicle["id"],
                clean_kind,
                clean_interval_hours,
                clean_interval_km,
                base_hours,
                base_km,
                clean_last_on,
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "vehicle": vehicle["code"], "kind": clean_kind},
        )
    return _schedule_view(store.conn, clean_code)


def _baseline(
    vehicle: dict[str, object], last_km: int | None, last_hours: int | None
) -> tuple[int, int]:
    """Baseline meters: default the register, never ahead of it."""
    clean_km = validation.optional_int(
        last_km, "last_km", minimum=0, maximum=fc.MAX_ODOMETER_KM
    )
    clean_hours = validation.optional_int(
        last_hours, "last_hours", minimum=0, maximum=fc.MAX_ENGINE_HOURS
    )
    if clean_km is not None and clean_km > fc.num(vehicle, "odometer_km"):
        raise ValidationError(
            f"last_km {clean_km} is ahead of the odometer {vehicle['odometer_km']}",
            code="baseline_ahead",
        )
    if clean_hours is not None and clean_hours > fc.num(vehicle, "engine_hours"):
        raise ValidationError(
            f"last_hours {clean_hours} is ahead of engine hours {vehicle['engine_hours']}",
            code="baseline_ahead",
        )
    return (
        fc.num(vehicle, "odometer_km") if clean_km is None else clean_km,
        fc.num(vehicle, "engine_hours") if clean_hours is None else clean_hours,
    )


def list_schedules(
    conn: sqlite3.Connection,
    *,
    vehicle_code: str | None = None,
    kind: str | None = None,
    status: str | None = None,
    state: str | None = None,
) -> list[dict[str, object]]:
    clean_kind = validation.optional_choice(kind, "kind", vocab_fleet.SERVICE_KINDS)
    clean_status = validation.optional_choice(status, "status", vocab_fleet.SERVICE_STATUSES)
    clean_state = validation.optional_choice(state, "state", ("ok", "due_soon", "overdue"))
    vehicle_pk = None
    if vehicle_code:
        from ridgeward import fleet

        vehicle_pk = fc.num(fleet.get_vehicle(conn, vehicle_code), "id")
    rows = conn.execute(
        _SELECT
        + "WHERE (? IS NULL OR s.vehicle_id = ?) AND (? IS NULL OR s.kind = ?) "
        "AND (? IS NULL OR s.status = ?) ORDER BY v.code, s.kind, s.code",
        (vehicle_pk, vehicle_pk, clean_kind, clean_kind, clean_status, clean_status),
    ).fetchall()
    views = [_view(row) for row in rows]
    if clean_state is not None:
        views = [view for view in views if view["state"] == clean_state]
    return views


def complete_schedule(
    store: Store,
    actor: str,
    code: str,
    *,
    cost_cents: int,
    done_on: str | None = None,
    odometer_km: int | None = None,
    engine_hours: int | None = None,
    notes: str = "",
) -> dict[str, object]:
    """Book a completion: baseline and register meters advance together."""
    clean_cost = validation.require_int(cost_cents, "cost_cents", minimum=0, maximum=100_000_000)
    day = fc.clean_day(done_on, "done_on")
    clean_notes = validation.optional_text(notes, "notes")
    with store.write_transaction():
        schedule = _schedule_view(store.conn, code)
        if schedule["status"] != "active":
            raise ConflictError(
                f"service schedule {code} is {schedule['status']}, not active",
                code="service_schedule_not_active",
            )
        vehicle = fc.workshop_vehicle(
            store.conn, str(schedule["vehicle_code"]), "service completions"
        )
        clean_km, clean_hours = fc.check_readings(vehicle, odometer_km, engine_hours)
        if clean_km < fc.num(schedule, "last_km") or clean_hours < fc.num(
            schedule, "last_hours"
        ):
            raise ValidationError(
                "completion meters sit behind the schedule baseline",
                code="completion_behind_baseline",
            )
        completion_id = records.insert(
            store.conn,
            "INSERT INTO fleet_service_completions(schedule_id, vehicle_id, done_on, "
            "engine_hours, odometer_km, cost_cents, notes, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                schedule["id"],
                vehicle["id"],
                timeutil.format_date(day),
                clean_hours,
                clean_km,
                clean_cost,
                clean_notes,
                timeutil.now_stamp(),
            ),
        )
        store.conn.execute(
            "UPDATE fleet_service_schedules SET last_hours = ?, last_km = ?, last_on = ?, "
            "updated_at = ? WHERE id = ?",
            (
                clean_hours,
                clean_km,
                timeutil.format_date(day),
                timeutil.now_stamp(),
                schedule["id"],
            ),
        )
        fc.advance_readings(store, fc.num(vehicle, "id"), clean_km, clean_hours)
        store.audit(
            actor,
            "service_complete",
            "fleet_service_schedule",
            fc.num(schedule, "id"),
            {
                "code": code,
                "vehicle": vehicle["code"],
                "completion_id": completion_id,
                "cost_cents": clean_cost,
            },
        )
    view = _schedule_view(store.conn, code)
    view["completion_id"] = completion_id
    view["cost_cents"] = clean_cost
    view["done_on"] = timeutil.format_date(day)
    return view


def service_due(
    conn: sqlite3.Connection, *, vehicle_code: str | None = None
) -> list[dict[str, object]]:
    """Active schedules due soon or overdue, worst remaining first.

    Overdue service flags attention here and in the availability
    report; the list itself is the problem answer, so the handler
    exits 1 whenever it is non-empty.
    """
    rows = [
        view
        for view in list_schedules(conn, vehicle_code=vehicle_code, status="active")
        if view["state"] != "ok"
    ]

    def worst(view: dict[str, object]) -> tuple[int, int, str]:
        hours = view["remaining_hours"]
        km = view["remaining_km"]
        return (
            0 if view["state"] == "overdue" else 1,
            min(
                int(str(hours)) if hours is not None else 10**9,
                int(str(km)) if km is not None else 10**9,
            ),
            str(view["code"]),
        )

    return sorted(rows, key=worst)
