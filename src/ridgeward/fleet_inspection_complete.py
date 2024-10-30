"""Fleet inspection completion and the derived verdict.

Split from fleet_inspections: opening an inspection and
recording its items stay there; deriving pass or fail and
pulling a critical-defect vehicle out of service live here.
"""

from __future__ import annotations

from ridgeward import fleet, records, timeutil, vocab_fleet
from ridgeward import fleet_common as fc
from ridgeward.errors import ConflictError
from ridgeward.fleet_inspections import inspection_view
from ridgeward.store import Store


def complete_inspection(store: Store, actor: str, code: str) -> dict[str, object]:
    """Derive the verdict once every daily-check item is recorded.

    Any failed item fails the inspection. A critical defect also
    pulls an in-service vehicle out of service in this same
    transaction, so readiness is lost the moment it is disproved,
    not whenever someone next edits the register.
    """
    with store.write_transaction():
        inspection = inspection_view(store.conn, code)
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
            records.apply_status(store, actor, "vehicles", "vehicle", vehicle, "out_of_service")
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
    entry = inspection_view(store.conn, code)
    entry["vehicle_status"] = fleet.get_vehicle(store.conn, str(entry["vehicle_code"]))["status"]
    entry["gate"] = fc.inspection_gate(
        store.conn, fleet.get_vehicle(store.conn, str(entry["vehicle_code"]))
    )
    return entry
