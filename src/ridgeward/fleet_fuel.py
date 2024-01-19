"""Fleet fuel logs and the fleet summary.

Fuel is logged against a vehicle with readings that only move
forward, in exact tenths of a litre and exact cents; the summary
states vehicles by status, maintenance spend, fuel totals, and the
maintenance due now. The vehicle register stays in ``fleet`` and maintenance
records in ``fleet_maintenance``.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.fleet import get_vehicle
from ridgeward.fleet_maintenance import maintenance_due
from ridgeward.store import Store

_FUEL_FIELDS = (
    "id",
    "vehicle_code",
    "logged_at",
    "litres_tenths",
    "odometer_km",
    "engine_hours",
    "cost_cents",
)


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
        store.execute_audited(
            actor,
            "fuel",
            "vehicle",
            records.record_id(vehicle),
            "UPDATE vehicles SET odometer_km = ?, "
            "engine_hours = COALESCE(?, engine_hours), updated_at = ? WHERE id = ?",
            (clean_odometer, clean_hours, timeutil.now_stamp(), vehicle["id"]),
            {"code": vehicle["code"], "litres_tenths": clean_litres, "cost_cents": clean_cost},
        )
    row = store.conn.execute(
        "SELECT f.*, v.code AS vehicle_code FROM fuel_logs f "
        "JOIN vehicles v ON v.id = f.vehicle_id WHERE f.id = ?",
        (new_id,),
    ).fetchone()
    return records.row_dict(row, _FUEL_FIELDS)


def fleet_summary(conn: records.Connection) -> dict[str, object]:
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
