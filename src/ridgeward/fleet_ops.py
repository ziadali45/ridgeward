"""Fleet operations: wear, operator licences, assignments.

Wear measurements record remaining tyre tread or track depth in
exact tenths of a millimetre against the component limit; the
state is derived -- critical at or below the limit, worn inside
the ordering margin above it, ok beyond that -- and only the
latest measurement per component and position speaks for the
machine. Operator licences bind one member to one vehicle kind
inside a validity window. Assignments put a licensed operator on
an in-service vehicle for a timed window and refuse any overlap
for the operator or the vehicle, so nobody and no machine is
ever in two places at once.
"""

from __future__ import annotations

import sqlite3

from ridgeward import fleet, fleet_common as fc
from ridgeward import members, records, timeutil, validation, vocab_fleet
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_WEAR_SELECT = (
    "SELECT w.*, v.code AS vehicle_code FROM fleet_wear_measurements w "
    "JOIN vehicles v ON v.id = w.vehicle_id "
)
_WEAR_FIELDS = tuple(
    "id vehicle_code component position measured_on remaining_tenths_mm "
    "limit_tenths_mm odometer_km engine_hours notes".split()
)


def _wear_state(remaining: int, limit: int) -> str:
    if remaining <= limit:
        return "critical"
    if remaining <= limit + vocab_fleet.WEAR_WORN_MARGIN_TENTHS_MM:
        return "worn"
    return "ok"


def _wear_view(row: sqlite3.Row) -> dict[str, object]:
    entry = records.row_dict(row, _WEAR_FIELDS)
    entry["margin_tenths_mm"] = int(row["remaining_tenths_mm"]) - int(row["limit_tenths_mm"])
    entry["state"] = _wear_state(int(row["remaining_tenths_mm"]), int(row["limit_tenths_mm"]))
    return entry


def record_wear(
    store: Store,
    actor: str,
    *,
    vehicle_code: str,
    component: str,
    position: str,
    remaining_tenths_mm: int,
    limit_tenths_mm: int,
    measured_on: str | None = None,
    odometer_km: int | None = None,
    engine_hours: int | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_component = validation.require_choice(
        component, "component", vocab_fleet.WEAR_COMPONENTS
    )
    clean_position = validation.require_choice(position, "position", vocab_fleet.WEAR_POSITIONS)
    clean_remaining = validation.require_int(
        remaining_tenths_mm,
        "remaining_tenths_mm",
        minimum=0,
        maximum=vocab_fleet.MAX_WEAR_TENTHS_MM,
    )
    clean_limit = validation.require_int(
        limit_tenths_mm, "limit_tenths_mm", minimum=0, maximum=vocab_fleet.MAX_WEAR_TENTHS_MM
    )
    day = fc.clean_day(measured_on, "measured_on")
    clean_notes = validation.optional_text(notes, "notes")
    with store.write_transaction():
        vehicle = fc.workshop_vehicle(store.conn, vehicle_code, "new wear measurements")
        clean_km, clean_hours = fc.check_readings(vehicle, odometer_km, engine_hours)
        line_id = records.insert(
            store.conn,
            "INSERT INTO fleet_wear_measurements(vehicle_id, component, position, "
            "measured_on, remaining_tenths_mm, limit_tenths_mm, odometer_km, "
            "engine_hours, notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                vehicle["id"],
                clean_component,
                clean_position,
                timeutil.format_date(day),
                clean_remaining,
                clean_limit,
                clean_km,
                clean_hours,
                clean_notes,
                timeutil.now_stamp(),
            ),
        )
        fc.advance_readings(store, fc.num(vehicle, "id"), clean_km, clean_hours)
        store.audit(
            actor,
            "wear_measurement",
            "vehicle",
            fc.num(vehicle, "id"),
            {
                "code": vehicle["code"],
                "line_id": line_id,
                "component": clean_component,
                "position": clean_position,
                "state": _wear_state(clean_remaining, clean_limit),
            },
        )
    row = store.conn.execute(_WEAR_SELECT + "WHERE w.id = ?", (line_id,)).fetchone()
    return _wear_view(row)


def list_wear(
    conn: sqlite3.Connection,
    *,
    vehicle_code: str | None = None,
    component: str | None = None,
    latest_only: bool = False,
    state: str | None = None,
) -> list[dict[str, object]]:
    clean_component = validation.optional_choice(
        component, "component", vocab_fleet.WEAR_COMPONENTS
    )
    clean_state = validation.optional_choice(state, "state", ("ok", "worn", "critical"))
    vehicle_pk = fc.num(fleet.get_vehicle(conn, vehicle_code), "id") if vehicle_code else None
    rows = conn.execute(
        _WEAR_SELECT
        + "WHERE (? IS NULL OR w.vehicle_id = ?) AND (? IS NULL OR w.component = ?) "
        "ORDER BY v.code, w.component, w.position, w.measured_on, w.id",
        (vehicle_pk, vehicle_pk, clean_component, clean_component),
    ).fetchall()
    views = [_wear_view(row) for row in rows]
    if latest_only:
        newest: dict[tuple[object, object, object], dict[str, object]] = {}
        for view in views:
            key = (view["vehicle_code"], view["component"], view["position"])
            newest[key] = view
        views = [newest[key] for key in sorted(newest, key=lambda k: tuple(str(x) for x in k))]
    if clean_state is not None:
        views = [view for view in views if view["state"] == clean_state]
    return views
