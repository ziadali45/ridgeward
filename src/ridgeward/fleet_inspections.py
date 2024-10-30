"""Daily vehicle inspections and the earned in-service gate.

An inspection opens against one vehicle with an active inspector
and the exact meter readings at the check. Each daily-check item
is recorded once with a result and, for a failure, a defect
severity: a passing or not-applicable item carries no severity,
a failed item must name one. Completing requires every item on
the list recorded; the verdict is derived -- any failed item
fails the inspection -- and a critical defect pulls an
in-service vehicle out of service in the same transaction.
Returning to service afterwards is earned through the gate in
fleet_common: a current passing inspection, no critical defect.
"""

from __future__ import annotations

from ridgeward import fleet, members, records, timeutil, validation, vocab_fleet
from ridgeward import fleet_common as fc
from ridgeward.store import Store

_SELECT = (
    "SELECT i.*, v.code AS vehicle_code, m.code AS inspector_code, "
    "(SELECT COUNT(*) FROM fleet_inspection_items t WHERE t.inspection_id = i.id) "
    "AS items_recorded, "
    "(SELECT COUNT(*) FROM fleet_inspection_items t WHERE t.inspection_id = i.id "
    "AND t.result = 'fail') AS items_failed, "
    "(SELECT COUNT(*) FROM fleet_inspection_items t WHERE t.inspection_id = i.id "
    "AND t.severity = 'critical') AS critical_defects "
    "FROM fleet_inspections i JOIN vehicles v ON v.id = i.vehicle_id "
    "JOIN members m ON m.id = i.inspector_member_id "
)
_FIELDS = (
    "id",
    "code",
    "vehicle_code",
    "inspector_code",
    "inspected_on",
    "odometer_km",
    "engine_hours",
    "status",
    "result",
    "notes",
    "items_recorded",
    "items_failed",
    "critical_defects",
)


def inspection_view(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _SELECT + "WHERE i.code = ?", code, "inspection", "inspection_not_found"
    )
    return records.row_dict(row, _FIELDS)


def create_inspection(
    store: Store,
    actor: str,
    *,
    code: str,
    vehicle_code: str,
    inspector_code: str,
    inspected_on: str | None = None,
    odometer_km: int | None = None,
    engine_hours: int | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "inspection code")
    day = fc.clean_day(inspected_on, "inspected_on")
    clean_notes = validation.optional_text(notes, "notes")
    with store.write_transaction():
        vehicle = fc.workshop_vehicle(store.conn, vehicle_code, "new inspections")
        inspector_pk = members.active_member_id(store.conn, inspector_code, "inspector")
        clean_km, clean_hours = fc.check_readings(vehicle, odometer_km, engine_hours)
        records.ensure_code_available(
            store.conn,
            "fleet_inspections",
            clean_code,
            label="inspection",
            error_code="duplicate_inspection_code",
        )
        store.insert_stamped(
            actor,
            "create",
            "fleet_inspection",
            "INSERT INTO fleet_inspections(code, vehicle_id, inspector_member_id, "
            "inspected_on, odometer_km, engine_hours, status, notes, created_at, "
            "updated_at) VALUES (?, ?, ?, ?, ?, ?, 'open', ?, ?, ?)",
            (
                clean_code,
                vehicle["id"],
                inspector_pk,
                timeutil.format_date(day),
                clean_km,
                clean_hours,
                clean_notes,
            ),
            {"code": clean_code, "vehicle": vehicle["code"], "inspector": inspector_code},
        )
        fc.advance_readings(store, fc.num(vehicle, "id"), clean_km, clean_hours)
    return inspection_view(store.conn, clean_code)


def list_inspections(
    conn: records.Connection,
    *,
    vehicle_code: str | None = None,
    status: str | None = None,
    result: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab_fleet.INSPECTION_STATUSES)
    clean_result = validation.optional_choice(result, "result", ("pass", "fail"))
    vehicle_pk = fc.num(fleet.get_vehicle(conn, vehicle_code), "id") if vehicle_code else None
    rows = conn.execute(
        _SELECT + "WHERE (? IS NULL OR i.vehicle_id = ?) AND (? IS NULL OR i.status = ?) "
        "AND (? IS NULL OR i.result = ?) ORDER BY i.inspected_on DESC, i.id DESC",
        (vehicle_pk, vehicle_pk, clean_status, clean_status, clean_result, clean_result),
    ).fetchall()
    return [records.row_dict(row, _FIELDS) for row in rows]
