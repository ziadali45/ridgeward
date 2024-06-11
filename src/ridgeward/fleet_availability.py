"""Fleet availability report: readiness per vehicle in a window.

Split from fleet_reports: fuel consumption and workshop
cost stay there; availability derives each vehicle
readiness from its stored state over the window.
"""

from __future__ import annotations

import sqlite3

from ridgeward import fleet
from ridgeward import fleet_common as fc


def _holds_by_vehicle(
    conn: sqlite3.Connection,
) -> tuple[dict[str, list[str]], dict[str, list[str]], dict[str, list[str]]]:
    """Overdue services, critical work orders, and critical wear by vehicle."""
    from ridgeward import fleet_service_completion, fleet_wear

    overdue: dict[str, list[str]] = {}
    for view in fleet_service_completion.service_due(conn):
        if view["state"] == "overdue":
            overdue.setdefault(str(view["vehicle_code"]), []).append(str(view["code"]))
    critical_work: dict[str, list[str]] = {}
    for row in conn.execute(
        "SELECT w.code, v.code AS vehicle_code FROM fleet_work_orders w "
        "JOIN vehicles v ON v.id = w.vehicle_id "
        "WHERE w.status = 'open' AND w.priority = 'critical' ORDER BY w.code"
    ).fetchall():
        critical_work.setdefault(str(row["vehicle_code"]), []).append(str(row["code"]))
    critical_wear: dict[str, list[str]] = {}
    for view in fleet_wear.list_wear(conn, latest_only=True, state="critical"):
        critical_wear.setdefault(str(view["vehicle_code"]), []).append(
            f"{view['component']}:{view['position']}"
        )
    return overdue, critical_work, critical_wear


def availability_report(conn: sqlite3.Connection, *, kind: str | None = None) -> dict[str, object]:
    """Each vehicle's readiness with every hold named.

    Available means in service, inspection gate currently earned,
    no overdue service, no open critical work order, and no
    critical latest wear. Overdue service flags attention here
    exactly as in service-due; the handler exits 1 while any
    vehicle is held back.
    """
    from ridgeward import validation, vocab

    clean_kind = validation.optional_choice(kind, "kind", vocab.VEHICLE_KINDS)
    overdue, critical_work, critical_wear = _holds_by_vehicle(conn)
    vehicles = []
    for vehicle in fleet.list_vehicles(conn, kind=clean_kind):
        if vehicle["status"] == "retired":
            continue
        code = str(vehicle["code"])
        gate = fc.inspection_gate(conn, vehicle)
        holds: list[str] = []
        if vehicle["status"] != "in_service":
            holds.append(f"status_{vehicle['status']}")
        if not gate["eligible"]:
            holds.append(f"inspection_{gate['reason']}")
        if code in overdue:
            holds.append("service_overdue")
        if code in critical_work:
            holds.append("critical_work_open")
        if code in critical_wear:
            holds.append("wear_critical")
        vehicles.append(
            {
                "vehicle_code": code,
                "kind": vehicle["kind"],
                "status": vehicle["status"],
                "available": not holds,
                "holds": holds,
                "inspection": gate,
                "overdue_services": overdue.get(code, []),
                "critical_work_orders": critical_work.get(code, []),
                "critical_wear": critical_wear.get(code, []),
            }
        )
    held = [v for v in vehicles if not v["available"]]
    return {
        "vehicles": vehicles,
        "available_count": len(vehicles) - len(held),
        "held_count": len(held),
        "attention": bool(held),
    }
