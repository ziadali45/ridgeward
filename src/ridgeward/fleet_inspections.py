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

import sqlite3

from ridgeward import fleet, fleet_common as fc
from ridgeward import members, records, timeutil, validation, vocab_fleet
from ridgeward.errors import ConflictError, ValidationError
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
_FIELDS = tuple(
    "id code vehicle_code inspector_code inspected_on odometer_km "
    "engine_hours status result notes items_recorded items_failed "
    "critical_defects".split()
)


def _view(conn: sqlite3.Connection, code: str) -> dict[str, object]:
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
        stamp = timeutil.now_stamp()
        store.insert_audited(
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
                stamp,
                stamp,
            ),
            {"code": clean_code, "vehicle": vehicle["code"], "inspector": inspector_code},
        )
        fc.advance_readings(store, fc.num(vehicle, "id"), clean_km, clean_hours)
    return _view(store.conn, clean_code)


def add_item(
    store: Store,
    actor: str,
    code: str,
    *,
    item: str,
    result: str,
    severity: str = "none",
    notes: str = "",
) -> dict[str, object]:
    """Record one daily-check item exactly once, severity honest."""
    clean_item = validation.require_choice(item, "item", vocab_fleet.INSPECTION_ITEMS)
    clean_result = validation.require_choice(result, "result", vocab_fleet.INSPECTION_RESULTS)
    clean_severity = validation.require_choice(
        severity, "severity", vocab_fleet.DEFECT_SEVERITIES
    )
    if clean_result == "fail" and clean_severity == "none":
        raise ValidationError(
            f"failed item {clean_item} needs a defect severity", code="severity_required"
        )
    if clean_result != "fail" and clean_severity != "none":
        raise ValidationError(
            f"item {clean_item} {clean_result} cannot carry severity {clean_severity}",
            code="severity_not_allowed",
        )
    clean_notes = validation.optional_text(notes, "notes")
    with store.write_transaction():
        inspection = _view(store.conn, code)
        if inspection["status"] != "open":
            raise ConflictError(
                f"inspection {code} is {inspection['status']}; items are closed",
                code="inspection_not_open",
            )
        existing = store.conn.execute(
            "SELECT id FROM fleet_inspection_items WHERE inspection_id = ? AND item = ?",
            (inspection["id"], clean_item),
        ).fetchone()
        if existing is not None:
            raise ConflictError(
                f"inspection {code} already records item {clean_item}",
                code="duplicate_inspection_item",
            )
        line_id = records.insert(
            store.conn,
            "INSERT INTO fleet_inspection_items(inspection_id, item, result, severity, "
            "notes, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                inspection["id"],
                clean_item,
                clean_result,
                clean_severity,
                clean_notes,
                timeutil.now_stamp(),
            ),
        )
        store.audit(
            actor,
            "inspection_item",
            "fleet_inspection",
            fc.num(inspection, "id"),
            {
                "code": code,
                "line_id": line_id,
                "item": clean_item,
                "result": clean_result,
                "severity": clean_severity,
            },
        )
    entry = _view(store.conn, code)
    entry["line_id"] = line_id
    entry["items_remaining"] = len(vocab_fleet.INSPECTION_ITEMS) - fc.num(
        entry, "items_recorded"
    )
    return entry


def list_inspections(
    conn: sqlite3.Connection,
    *,
    vehicle_code: str | None = None,
    status: str | None = None,
    result: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(
        status, "status", vocab_fleet.INSPECTION_STATUSES
    )
    clean_result = validation.optional_choice(result, "result", ("pass", "fail"))
    vehicle_pk = (
        fc.num(fleet.get_vehicle(conn, vehicle_code), "id") if vehicle_code else None
    )
    rows = conn.execute(
        _SELECT
        + "WHERE (? IS NULL OR i.vehicle_id = ?) AND (? IS NULL OR i.status = ?) "
        "AND (? IS NULL OR i.result = ?) ORDER BY i.inspected_on DESC, i.id DESC",
        (vehicle_pk, vehicle_pk, clean_status, clean_status, clean_result, clean_result),
    ).fetchall()
    return [records.row_dict(row, _FIELDS) for row in rows]


def complete_inspection(
    store: Store, actor: str, code: str
) -> dict[str, object]:
    """Derive the verdict once every daily-check item is recorded.

    Any failed item fails the inspection. A critical defect also
    pulls an in-service vehicle out of service in this same
    transaction, so readiness is lost the moment it is disproved,
    not whenever someone next edits the register.
    """
    with store.write_transaction():
        inspection = _view(store.conn, code)
        if inspection["status"] != "open":
            raise ConflictError(
                f"inspection {code} is already {inspection['status']}",
                code="inspection_not_open",
            )
        recorded = {
            str(row["item"])
            for row in store.conn.execute(
                "SELECT item FROM fleet_inspection_items WHERE inspection_id = ?",
                (inspection["id"],),
            ).fetchall()
        }
        missing = [item for item in vocab_fleet.INSPECTION_ITEMS if item not in recorded]
        if missing:
            raise ConflictError(
                f"inspection {code} is missing items: {', '.join(missing)}",
                code="inspection_incomplete",
            )
        verdict = "fail" if fc.num(inspection, "items_failed") else "pass"
        store.conn.execute(
            "UPDATE fleet_inspections SET status = 'completed', result = ?, "
            "updated_at = ? WHERE id = ?",
            (verdict, timeutil.now_stamp(), inspection["id"]),
        )
        vehicle = fleet.get_vehicle(store.conn, str(inspection["vehicle_code"]))
        pulled = False
        if fc.num(inspection, "critical_defects") and vehicle["status"] == "in_service":
            records.apply_status(
                store, actor, "vehicles", "vehicle", vehicle, "out_of_service"
            )
            pulled = True
        store.audit(
            actor,
            "inspection_complete",
            "fleet_inspection",
            fc.num(inspection, "id"),
            {
                "code": code,
                "vehicle": vehicle["code"],
                "result": verdict,
                "critical_defects": inspection["critical_defects"],
                "vehicle_pulled_out_of_service": pulled,
            },
        )
    entry = _view(store.conn, code)
    entry["vehicle_status"] = fleet.get_vehicle(
        store.conn, str(entry["vehicle_code"])
    )["status"]
    entry["gate"] = fc.inspection_gate(
        store.conn, fleet.get_vehicle(store.conn, str(entry["vehicle_code"]))
    )
    return entry
