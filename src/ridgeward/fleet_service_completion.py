"""Fleet service completion and due state.

Completing a service advances the baseline to the completion
meters and books the exact-cent cost; due state derives from
the register meters against that baseline. Schedule creation stays in fleet_service and listing in
fleet_service_list."""

from __future__ import annotations

from ridgeward import fleet_common as fc
from ridgeward import records, timeutil, validation
from ridgeward.errors import ValidationError
from ridgeward.fleet_service import _schedule_view
from ridgeward.fleet_service_list import list_schedules
from ridgeward.store import Store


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
        records.require_status(
            schedule, "active", "service schedule", "service_schedule_not_active", item=code
        )
        vehicle = fc.workshop_vehicle(
            store.conn, str(schedule["vehicle_code"]), "service completions"
        )
        clean_km, clean_hours = fc.check_readings(vehicle, odometer_km, engine_hours)
        if clean_km < fc.num(schedule, "last_km") or clean_hours < fc.num(schedule, "last_hours"):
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
    conn: records.Connection, *, vehicle_code: str | None = None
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
