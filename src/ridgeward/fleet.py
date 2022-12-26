"""Snowcat and vehicle fleet: maintenance scheduling and fuel logs.

Odometer readings only move forward. A maintenance record is scheduled
against a date, an odometer reading, or both, and completing it records
the exact cost in USD cents. Overdue safety checks surface in the due
report instead of being silently rescheduled.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, NotFoundError, ValidationError
from ridgeward.store import Store

_VEHICLE_FIELDS_TEXT = "id code name kind status odometer_km engine_hours acquired_on notes"
_VEHICLE_FIELDS: tuple[str, ...] = tuple(_VEHICLE_FIELDS_TEXT.split())
_MAINTENANCE_SELECT = (
    "SELECT m.*, v.code AS vehicle_code FROM maintenance_records m "
    "JOIN vehicles v ON v.id = m.vehicle_id "
)
_MAINTENANCE_FIELDS_TEXT = (
    "id vehicle_code kind status due_on due_odometer_km completed_on cost_cents vendor notes"
)
_MAINTENANCE_FIELDS: tuple[str, ...] = tuple(_MAINTENANCE_FIELDS_TEXT.split())
_FUEL_FIELDS = (
    "id",
    "vehicle_code",
    "logged_at",
    "litres_tenths",
    "odometer_km",
    "engine_hours",
    "cost_cents",
)


get_vehicle = records.code_getter(
    "SELECT * FROM vehicles WHERE code = ?", _VEHICLE_FIELDS, "vehicle", "vehicle_not_found"
)


def create_vehicle(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    status: str = "in_service",
    odometer_km: int = 0,
    engine_hours: int = 0,
    acquired_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "vehicle code")
    clean_name = validation.require_text(name, "name", max_length=120)
    clean_kind = validation.require_choice(kind, "kind", vocab.VEHICLE_KINDS)
    clean_status = validation.require_choice(status, "status", vocab.VEHICLE_STATUSES)
    clean_odometer = validation.require_int(
        odometer_km, "odometer_km", minimum=0, maximum=10_000_000
    )
    clean_hours = validation.require_int(engine_hours, "engine_hours", minimum=0, maximum=1_000_000)
    clean_acquired = (
        timeutil.format_date(timeutil.parse_date(acquired_on, "acquired_on"))
        if acquired_on
        else None
    )
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        records.ensure_code_available(
            store.conn, "vehicles", clean_code, label="vehicle", error_code="duplicate_vehicle_code"
        )
        store.insert_audited(
            actor,
            "create",
            "vehicle",
            "INSERT INTO vehicles(code, name, kind, status, odometer_km, engine_hours, "
            "acquired_on, notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_name,
                clean_kind,
                clean_status,
                clean_odometer,
                clean_hours,
                clean_acquired,
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "kind": clean_kind},
        )
    return get_vehicle(store.conn, clean_code)


def set_vehicle_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab.VEHICLE_STATUSES)
    with store.write_transaction():
        vehicle = get_vehicle(store.conn, code)
        if vehicle["status"] == "retired" and clean_status != "retired":
            raise ConflictError(
                f"vehicle {vehicle['code']} is retired and cannot return to service",
                code="vehicle_retired",
            )
        records.require_status_change(vehicle, clean_status, "vehicle")
        if clean_status == "in_service":
            from ridgeward import fleet_common

            fleet_common.require_in_service_gate(store.conn, vehicle)
        records.apply_status(store, actor, "vehicles", "vehicle", vehicle, clean_status)
    return get_vehicle(store.conn, code)


def list_vehicles(
    conn: sqlite3.Connection, *, status: str | None = None, kind: str | None = None
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.VEHICLE_STATUSES)
    clean_kind = validation.optional_choice(kind, "kind", vocab.VEHICLE_KINDS)
    return records.list_rows(
        conn,
        "SELECT * FROM vehicles WHERE (? IS NULL OR status = ?) "
        "AND (? IS NULL OR kind = ?) ORDER BY code",
        (clean_status, clean_status, clean_kind, clean_kind),
        _VEHICLE_FIELDS,
    )


def schedule_maintenance(
    store: Store,
    actor: str,
    *,
    vehicle_code: str,
    kind: str,
    due_on: str | None = None,
    due_odometer_km: int | None = None,
    vendor: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_kind = validation.require_choice(kind, "kind", vocab.MAINTENANCE_KINDS)
    clean_due = timeutil.format_date(timeutil.parse_date(due_on, "due_on")) if due_on else None
    clean_due_km = validation.optional_int(
        due_odometer_km, "due_odometer_km", minimum=0, maximum=10_000_000
    )
    if clean_due is None and clean_due_km is None:
        raise ValidationError(
            "maintenance needs a due_on date, a due_odometer_km, or both",
            code="maintenance_due_required",
        )
    clean_vendor = validation.optional_text(vendor, "vendor", max_length=120)
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        vehicle = get_vehicle(store.conn, vehicle_code)
        if vehicle["status"] == "retired":
            raise ConflictError(
                f"vehicle {vehicle['code']} is retired; no new maintenance", code="vehicle_retired"
            )
        if clean_due_km is not None and clean_due_km < int(str(vehicle["odometer_km"])):
            raise ValidationError(
                f"due_odometer_km {clean_due_km} is behind the current odometer "
                f"{vehicle['odometer_km']}",
                code="due_odometer_behind",
            )
        new_id = records.insert(
            store.conn,
            "INSERT INTO maintenance_records(vehicle_id, kind, status, due_on, "
            "due_odometer_km, vendor, notes, created_at, updated_at) "
            "VALUES (?, ?, 'scheduled', ?, ?, ?, ?, ?, ?)",
            (
                vehicle["id"],
                clean_kind,
                clean_due,
                clean_due_km,
                clean_vendor,
                clean_notes,
                stamp,
                stamp,
            ),
        )
        store.audit(
            actor,
            "maintenance_schedule",
            "vehicle",
            records.record_id(vehicle),
            {"code": vehicle["code"], "kind": clean_kind, "maintenance_id": new_id},
        )
    row = store.conn.execute(_MAINTENANCE_SELECT + "WHERE m.id = ?", (new_id,)).fetchone()
    return records.row_dict(row, _MAINTENANCE_FIELDS)


def complete_maintenance(
    store: Store,
    actor: str,
    maintenance_id: int,
    *,
    cost_cents: int,
    completed_on: str | None = None,
    odometer_km: int | None = None,
) -> dict[str, object]:
    clean_id = validation.require_int(maintenance_id, "maintenance_id", minimum=1)
    clean_cost = validation.require_int(cost_cents, "cost_cents", minimum=0, maximum=100_000_000)
    completed = (
        timeutil.parse_date(completed_on, "completed_on") if completed_on else timeutil.today_utc()
    )
    if completed > timeutil.today_utc():
        raise ValidationError("completed_on must not be in the future", code="date_in_future")
    clean_odometer = validation.optional_int(
        odometer_km, "odometer_km", minimum=0, maximum=10_000_000
    )
    with store.write_transaction():
        row = store.conn.execute(_MAINTENANCE_SELECT + "WHERE m.id = ?", (clean_id,)).fetchone()
        if row is None:
            raise NotFoundError(
                f"no maintenance record with id {clean_id}", code="maintenance_not_found"
            )
        record = records.row_dict(row, _MAINTENANCE_FIELDS)
        if record["status"] != "scheduled":
            raise ConflictError(
                f"maintenance {clean_id} is {record['status']}, not scheduled",
                code="maintenance_not_scheduled",
            )
        vehicle = get_vehicle(store.conn, str(record["vehicle_code"]))
        if clean_odometer is not None and clean_odometer < int(str(vehicle["odometer_km"])):
            raise ValidationError("odometer_km must not go backwards", code="odometer_backwards")
        store.conn.execute(
            "UPDATE maintenance_records SET status = 'completed', completed_on = ?, "
            "cost_cents = ?, updated_at = ? WHERE id = ?",
            (timeutil.format_date(completed), clean_cost, timeutil.now_stamp(), clean_id),
        )
        if clean_odometer is not None:
            store.conn.execute(
                "UPDATE vehicles SET odometer_km = ?, updated_at = ? WHERE id = ?",
                (clean_odometer, timeutil.now_stamp(), vehicle["id"]),
            )
        store.audit(
            actor,
            "maintenance_complete",
            "vehicle",
            records.record_id(vehicle),
            {"code": vehicle["code"], "maintenance_id": clean_id, "cost_cents": clean_cost},
        )
    row = store.conn.execute(_MAINTENANCE_SELECT + "WHERE m.id = ?", (clean_id,)).fetchone()
    return records.row_dict(row, _MAINTENANCE_FIELDS)


def list_maintenance(
    conn: sqlite3.Connection, *, vehicle_code: str | None = None, status: str | None = None
) -> list[dict[str, object]]:
    vehicle_pk = records.record_id(get_vehicle(conn, vehicle_code)) if vehicle_code else None
    clean_status = validation.optional_choice(status, "status", vocab.MAINTENANCE_STATUSES)
    return records.list_rows(
        conn,
        _MAINTENANCE_SELECT
        + "WHERE (? IS NULL OR m.vehicle_id = ?) AND (? IS NULL OR m.status = ?) "
        "ORDER BY m.due_on IS NULL, m.due_on, m.id",
        (vehicle_pk, vehicle_pk, clean_status, clean_status),
        _MAINTENANCE_FIELDS,
    )


def maintenance_due(conn: sqlite3.Connection, *, within_days: int = 14) -> list[dict[str, object]]:
    """Scheduled work due by date within the window or already by odometer."""
    clean_window = validation.require_int(within_days, "within_days", minimum=0, maximum=365)
    rows = conn.execute(
        "SELECT m.*, v.code AS vehicle_code, v.odometer_km AS vehicle_odometer_km "
        "FROM maintenance_records m JOIN vehicles v ON v.id = m.vehicle_id "
        "WHERE m.status = 'scheduled' AND ("
        "(m.due_on IS NOT NULL AND m.due_on <= date('now', ?)) "
        "OR (m.due_odometer_km IS NOT NULL AND m.due_odometer_km <= v.odometer_km)) "
        "ORDER BY m.due_on IS NULL, m.due_on, v.code",
        (f"+{clean_window} days",),
    ).fetchall()
    due = []
    for row in rows:
        entry = records.row_dict(row, _MAINTENANCE_FIELDS)
        entry["overdue"] = bool(
            (entry["due_on"] and str(entry["due_on"]) < timeutil.format_date(timeutil.today_utc()))
            or (
                entry["due_odometer_km"] is not None
                and int(str(entry["due_odometer_km"])) <= int(str(row["vehicle_odometer_km"]))
            )
        )
        due.append(entry)
    return due


def log_fuel(
    store: Store,
    actor: str,
    *,
    vehicle_code: str,
    litres_tenths: int,
    odometer_km: int,
    cost_cents: int,
    logged_at: str | None = None,
    engine_hours: int | None = None,
) -> dict[str, object]:
    clean_litres = validation.require_int(
        litres_tenths, "litres_tenths", minimum=1, maximum=100_000
    )
    clean_odometer = validation.require_int(
        odometer_km, "odometer_km", minimum=0, maximum=10_000_000
    )
    clean_cost = validation.require_int(cost_cents, "cost_cents", minimum=0, maximum=100_000_000)
    clean_hours = validation.optional_int(
        engine_hours, "engine_hours", minimum=0, maximum=1_000_000
    )
    logged = timeutil.parse_datetime(logged_at, "logged_at") if logged_at else timeutil.now_utc()
    if logged > timeutil.now_utc():
        raise ValidationError("logged_at must not be in the future", code="date_in_future")
    with store.write_transaction():
        vehicle = get_vehicle(store.conn, vehicle_code)
        if vehicle["status"] == "retired":
            raise ConflictError(f"vehicle {vehicle['code']} is retired", code="vehicle_retired")
        if clean_odometer < int(str(vehicle["odometer_km"])):
            raise ValidationError(
                f"odometer_km {clean_odometer} is behind the recorded {vehicle['odometer_km']}",
                code="odometer_backwards",
            )
        if clean_hours is not None and clean_hours < int(str(vehicle["engine_hours"])):
            raise ValidationError(
                f"engine_hours {clean_hours} is behind the recorded {vehicle['engine_hours']}",
                code="engine_hours_backwards",
            )
        new_id = records.insert(
            store.conn,
            "INSERT INTO fuel_logs(vehicle_id, logged_at, litres_tenths, odometer_km, "
            "engine_hours, cost_cents, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                vehicle["id"],
                logged.strftime("%Y-%m-%dT%H:%M:%S"),
                clean_litres,
                clean_odometer,
                clean_hours,
                clean_cost,
                timeutil.now_stamp(),
            ),
        )
        store.conn.execute(
            "UPDATE vehicles SET odometer_km = ?, "
            "engine_hours = COALESCE(?, engine_hours), updated_at = ? WHERE id = ?",
            (clean_odometer, clean_hours, timeutil.now_stamp(), vehicle["id"]),
        )
        store.audit(
            actor,
            "fuel",
            "vehicle",
            records.record_id(vehicle),
            {"code": vehicle["code"], "litres_tenths": clean_litres, "cost_cents": clean_cost},
        )
    row = store.conn.execute(
        "SELECT f.*, v.code AS vehicle_code FROM fuel_logs f "
        "JOIN vehicles v ON v.id = f.vehicle_id WHERE f.id = ?",
        (new_id,),
    ).fetchone()
    return records.row_dict(row, _FUEL_FIELDS)


def fleet_summary(conn: sqlite3.Connection) -> dict[str, object]:
    by_status = conn.execute(
        "SELECT status, COUNT(*) AS n FROM vehicles GROUP BY status"
    ).fetchall()
    spend = conn.execute(
        "SELECT COALESCE(SUM(cost_cents), 0) AS total FROM maintenance_records "
        "WHERE status = 'completed'"
    ).fetchone()
    fuel = conn.execute(
        "SELECT COALESCE(SUM(litres_tenths), 0) AS litres, "
        "COALESCE(SUM(cost_cents), 0) AS cost FROM fuel_logs"
    ).fetchone()
    return {
        "vehicles_by_status": {row["status"]: row["n"] for row in by_status},
        "maintenance_spend_cents": spend["total"],
        "fuel_litres_tenths": fuel["litres"],
        "fuel_cost_cents": fuel["cost"],
        "due_now": maintenance_due(conn, within_days=0),
    }
