"""Shared mechanics for the fleet workshop modules.

One home for the rules every workshop area repeats: a vehicle
that exists and is not retired before new workshop records open
against it, exact integer readings that only move forward,
optional days that never sit in the future, round-half-up scaled
ratios for consumption, and the earned in-service gate -- a
completed passing daily inspection inside its validity window
with no critical defect on that inspection. The literal SQL and
the area rules stay in the service, work, inspection, operations,
and report modules; only the shared mechanics live here.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from ridgeward import fleet, records, timeutil, validation, vocab_fleet
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

# Re-exported for the workshop modules, which state their SQL and
# rules locally but share these mechanics under one import.
__all__ = ["records", "timeutil", "validation", "vocab_fleet"]

MAX_ODOMETER_KM = 10_000_000
MAX_ENGINE_HOURS = 1_000_000


def num(record: dict[str, object], key: str) -> int:
    """One integer field of a record dict, without stringly call sites."""
    return int(str(record[key]))


def ratio_round(numerator: int, denominator: int) -> int:
    """Round-half-up integer division for non-negative values."""
    return (2 * numerator + denominator) // (2 * denominator)


def clean_day(value: str | None, field: str) -> date:
    """An optional workshop day defaulting to today, never future."""
    day = timeutil.parse_date(value, field) if value else timeutil.today_utc()
    if day > timeutil.today_utc():
        raise ValidationError(f"{field} must not be in the future", code="date_in_future")
    return day


def clean_moment(value: str | None, field: str) -> datetime:
    """A required timestamp, parsed exactly as entered."""
    if not value:
        raise ValidationError(f"{field} is required", code="moment_required")
    return timeutil.parse_datetime(value, field)


def workshop_vehicle(conn: sqlite3.Connection, code: str, action: str) -> dict[str, object]:
    """A vehicle that may take new workshop records: exists, not retired."""
    vehicle = fleet.get_vehicle(conn, code)
    if vehicle["status"] == "retired":
        raise ConflictError(
            f"vehicle {vehicle['code']} is retired; no {action}", code="vehicle_retired"
        )
    return vehicle


def check_readings(
    vehicle: dict[str, object], odometer_km: int | None, engine_hours: int | None
) -> tuple[int, int]:
    """Validate readings against the register; meters only move forward."""
    clean_km = validation.optional_int(
        odometer_km, "odometer_km", minimum=0, maximum=MAX_ODOMETER_KM
    )
    clean_hours = validation.optional_int(
        engine_hours, "engine_hours", minimum=0, maximum=MAX_ENGINE_HOURS
    )
    if clean_km is not None and clean_km < num(vehicle, "odometer_km"):
        raise ValidationError(
            f"odometer_km {clean_km} is behind the recorded {vehicle['odometer_km']}",
            code="odometer_backwards",
        )
    if clean_hours is not None and clean_hours < num(vehicle, "engine_hours"):
        raise ValidationError(
            f"engine_hours {clean_hours} is behind the recorded {vehicle['engine_hours']}",
            code="engine_hours_backwards",
        )
    return (
        num(vehicle, "odometer_km") if clean_km is None else clean_km,
        num(vehicle, "engine_hours") if clean_hours is None else clean_hours,
    )


def advance_readings(store: Store, vehicle_id: int, odometer_km: int, engine_hours: int) -> None:
    """Move the register meters to a validated reading, in-transaction."""
    store.conn.execute(
        "UPDATE vehicles SET odometer_km = ?, engine_hours = ?, updated_at = ? WHERE id = ?",
        (odometer_km, engine_hours, timeutil.now_stamp(), vehicle_id),
    )


def latest_completed_inspection(conn: sqlite3.Connection, vehicle_id: int) -> sqlite3.Row | None:
    """The newest completed daily check for one vehicle, if any."""
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM fleet_inspections WHERE vehicle_id = ? AND status = 'completed' "
        "ORDER BY inspected_on DESC, id DESC LIMIT 1",
        (vehicle_id,),
    ).fetchone()
    return row


def inspection_gate(
    conn: sqlite3.Connection, vehicle: dict[str, object], *, on: date | None = None
) -> dict[str, object]:
    """Why a vehicle may or may not (re)enter service, derived live.

    Earned means the latest completed inspection passed, sits
    inside the validity window ending ``on`` (today by default),
    and carries no critical defect item. Every refusal names its
    own stable code so the operator hears the exact blocker.
    """
    day = on or timeutil.today_utc()
    latest = latest_completed_inspection(conn, num(vehicle, "id"))
    if latest is None:
        return {"eligible": False, "reason": "no_inspection", "inspection_code": None}
    inspected = timeutil.parse_stored_date(str(latest["inspected_on"]))
    critical = conn.execute(
        "SELECT COUNT(*) AS n FROM fleet_inspection_items "
        "WHERE inspection_id = ? AND severity = 'critical'",
        (latest["id"],),
    ).fetchone()["n"]
    if critical:
        reason = "critical_defect"
    elif latest["result"] != "pass":
        reason = "inspection_failed"
    elif inspected < day - timedelta(days=vocab_fleet.INSPECTION_VALID_DAYS):
        reason = "inspection_stale"
    elif inspected > day:
        reason = "inspection_in_future"
    else:
        reason = "current_pass"
    return {
        "eligible": reason == "current_pass",
        "reason": reason,
        "inspection_code": latest["code"],
        "inspected_on": latest["inspected_on"],
        "critical_defects": int(critical),
    }


def require_in_service_gate(conn: sqlite3.Connection, vehicle: dict[str, object]) -> None:
    """Refuse an unearned return to service with the gate's own code."""
    gate = inspection_gate(conn, vehicle)
    if not gate["eligible"]:
        raise ConflictError(
            f"vehicle {vehicle['code']} cannot enter service: {gate['reason']}",
            code=f"vehicle_{gate['reason']}",
        )


def record_reading(
    store: Store,
    actor: str,
    code: str,
    *,
    odometer_km: int | None = None,
    engine_hours: int | None = None,
) -> dict[str, object]:
    """Record exact meter readings; at least one meter must move."""
    if odometer_km is None and engine_hours is None:
        raise ValidationError(
            "a reading needs --odometer-km, --engine-hours, or both",
            code="reading_required",
        )
    with store.write_transaction():
        vehicle = workshop_vehicle(store.conn, code, "new readings")
        clean_km, clean_hours = check_readings(vehicle, odometer_km, engine_hours)
        if clean_km == num(vehicle, "odometer_km") and clean_hours == num(vehicle, "engine_hours"):
            raise ValidationError(
                f"reading for {vehicle['code']} moves neither meter", code="no_changes"
            )
        advance_readings(store, num(vehicle, "id"), clean_km, clean_hours)
        store.audit(
            actor,
            "vehicle_reading",
            "vehicle",
            num(vehicle, "id"),
            {"code": vehicle["code"], "odometer_km": clean_km, "engine_hours": clean_hours},
        )
    return fleet.get_vehicle(store.conn, code)
