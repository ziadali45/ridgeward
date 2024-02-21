"""Fleet reports: fuel consumption, availability, workshop cost.

Consumption is exact integer arithmetic over logged tenths of a
litre: the fuel taken after the first fill in the window is what
the machine burned between the first and last meter readings, so
litres per engine hour and litres per hundred kilometres derive
from those spans, scaled by one hundred and rounded half up.
Availability derives each vehicle's readiness from its stored
status, the earned inspection gate, overdue service, and open
critical work -- a vehicle is available only when nothing holds
it back, and every hold is named. The cost report sums service
completions, work-order parts and labour, and fuel to the cent.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

from ridgeward import fleet, timeutil
from ridgeward import fleet_common as fc
from ridgeward.errors import ValidationError


def _window(from_on: str | None, to_on: str | None) -> tuple[str | None, str | None]:
    start = timeutil.format_date(timeutil.parse_date(from_on, "from_on")) if from_on else None
    end = timeutil.format_date(timeutil.parse_date(to_on, "to_on")) if to_on else None
    if start and end and end < start:
        raise ValidationError(f"to_on {end} precedes from_on {start}", code="window_backwards")
    return start, end


def _window_and_vehicle(
    conn: sqlite3.Connection,
    vehicle_code: str | None,
    from_on: str | None,
    to_on: str | None,
) -> tuple[str | None, str | None, int | None]:
    """The validated window and optional vehicle both reports share."""
    start, end = _window(from_on, to_on)
    vehicle_pk = fc.num(fleet.get_vehicle(conn, vehicle_code), "id") if vehicle_code else None
    return start, end, vehicle_pk


def _windowed_report(
    body: Callable[
        [sqlite3.Connection, str | None, str | None, int | None], list[dict[str, object]]
    ],
    *totals: tuple[str, str],
) -> Callable[..., dict[str, object]]:
    """One windowed per-vehicle report from its row builder.

    Window and vehicle validation, the envelope, and the summed
    totals are shared; the body states only its rows.
    """

    def report(
        conn: sqlite3.Connection,
        *,
        vehicle_code: str | None = None,
        from_on: str | None = None,
        to_on: str | None = None,
    ) -> dict[str, object]:
        start, end, vehicle_pk = _window_and_vehicle(conn, vehicle_code, from_on, to_on)
        vehicles = body(conn, start, end, vehicle_pk)
        payload: dict[str, object] = {"from_on": start, "to_on": end, "vehicles": vehicles}
        for key, field in totals:
            payload[key] = sum(fc.num(vehicle, field) for vehicle in vehicles)
        return payload

    return report


def _fuel_vehicles(
    conn: sqlite3.Connection, start: str | None, end: str | None, vehicle_pk: int | None
) -> list[dict[str, object]]:
    """Per-vehicle fuel totals and exact consumption over a window."""
    rows = conn.execute(
        "SELECT f.*, v.code AS vehicle_code FROM fuel_logs f "
        "JOIN vehicles v ON v.id = f.vehicle_id "
        "WHERE (? IS NULL OR f.vehicle_id = ?) "
        "AND (? IS NULL OR date(f.logged_at) >= ?) "
        "AND (? IS NULL OR date(f.logged_at) <= ?) "
        "ORDER BY v.code, f.logged_at, f.id",
        (vehicle_pk, vehicle_pk, start, start, end, end),
    ).fetchall()
    by_vehicle: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        by_vehicle.setdefault(str(row["vehicle_code"]), []).append(row)
    vehicles = []
    for code in sorted(by_vehicle):
        fills = by_vehicle[code]
        burned_tenths = sum(int(row["litres_tenths"]) for row in fills[1:])
        distance_km = int(fills[-1]["odometer_km"]) - int(fills[0]["odometer_km"])
        hour_readings = [
            int(row["engine_hours"]) for row in fills if row["engine_hours"] is not None
        ]
        hours_span = hour_readings[-1] - hour_readings[0] if len(hour_readings) >= 2 else 0
        vehicles.append(
            {
                "vehicle_code": code,
                "fills": len(fills),
                "litres_tenths": sum(int(row["litres_tenths"]) for row in fills),
                "cost_cents": sum(int(row["cost_cents"]) for row in fills),
                "distance_km": distance_km,
                "engine_hours_span": hours_span,
                "litres_per_hour_x100": (
                    fc.ratio_round(burned_tenths * 10, hours_span) if hours_span > 0 else None
                ),
                "litres_per_100km_x100": (
                    fc.ratio_round(burned_tenths * 1000, distance_km) if distance_km > 0 else None
                ),
            }
        )
    return vehicles


fuel_report = _windowed_report(
    _fuel_vehicles,
    ("total_litres_tenths", "litres_tenths"),
    ("total_cost_cents", "cost_cents"),
)


def availability_report(conn: sqlite3.Connection, *, kind: str | None = None) -> dict[str, object]:
    """Each vehicle's readiness with every hold named.

    Available means in service, inspection gate currently earned,
    no overdue service, no open critical work order, and no
    critical latest wear. Overdue service flags attention here
    exactly as in service-due; the handler exits 1 while any
    vehicle is held back.
    """
    from ridgeward import fleet_service_completion, fleet_wear, validation, vocab

    clean_kind = validation.optional_choice(kind, "kind", vocab.VEHICLE_KINDS)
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


def _cost_vehicles(
    conn: sqlite3.Connection, start: str | None, end: str | None, vehicle_pk: int | None
) -> list[dict[str, object]]:
    """Workshop spend per vehicle: service, parts, labour, fuel.

    Service completions count on their done day, work-order lines
    on the order's closed day (open orders report their lines
    separately as committed, never mixed into settled spend), and
    fuel on its logged day. Every figure is exact cents.
    """
    rows = conn.execute(
        "SELECT v.code AS vehicle_code, "
        "(SELECT COALESCE(SUM(cost_cents), 0) FROM fleet_service_completions c "
        "WHERE c.vehicle_id = v.id AND (? IS NULL OR c.done_on >= ?) "
        "AND (? IS NULL OR c.done_on <= ?)) AS service_cents, "
        "(SELECT COALESCE(SUM(p.total_cents), 0) FROM fleet_work_parts p "
        "JOIN fleet_work_orders w ON w.id = p.work_id "
        "WHERE w.vehicle_id = v.id AND w.status = 'closed' "
        "AND (? IS NULL OR w.closed_on >= ?) AND (? IS NULL OR w.closed_on <= ?)) "
        "AS parts_cents, "
        "(SELECT COALESCE(SUM(l.total_cents), 0) FROM fleet_work_labour l "
        "JOIN fleet_work_orders w ON w.id = l.work_id "
        "WHERE w.vehicle_id = v.id AND w.status = 'closed' "
        "AND (? IS NULL OR w.closed_on >= ?) AND (? IS NULL OR w.closed_on <= ?)) "
        "AS labour_cents, "
        "(SELECT COALESCE(SUM(p.total_cents), 0) FROM fleet_work_parts p "
        "JOIN fleet_work_orders w ON w.id = p.work_id "
        "WHERE w.vehicle_id = v.id AND w.status = 'open') AS open_parts_cents, "
        "(SELECT COALESCE(SUM(l.total_cents), 0) FROM fleet_work_labour l "
        "JOIN fleet_work_orders w ON w.id = l.work_id "
        "WHERE w.vehicle_id = v.id AND w.status = 'open') AS open_labour_cents, "
        "(SELECT COALESCE(SUM(cost_cents), 0) FROM fuel_logs f "
        "WHERE f.vehicle_id = v.id AND (? IS NULL OR date(f.logged_at) >= ?) "
        "AND (? IS NULL OR date(f.logged_at) <= ?)) AS fuel_cents "
        "FROM vehicles v WHERE (? IS NULL OR v.id = ?) ORDER BY v.code",
        (start, start, end, end) * 4 + (vehicle_pk, vehicle_pk),
    ).fetchall()
    vehicles = []
    for row in rows:
        settled = (
            int(row["service_cents"])
            + int(row["parts_cents"])
            + int(row["labour_cents"])
            + int(row["fuel_cents"])
        )
        vehicles.append(
            {
                "vehicle_code": row["vehicle_code"],
                "service_cents": int(row["service_cents"]),
                "parts_cents": int(row["parts_cents"]),
                "labour_cents": int(row["labour_cents"]),
                "fuel_cents": int(row["fuel_cents"]),
                "settled_cents": settled,
                "open_committed_cents": int(row["open_parts_cents"])
                + int(row["open_labour_cents"]),
            }
        )
    return vehicles


cost_report = _windowed_report(
    _cost_vehicles,
    ("settled_cents", "settled_cents"),
    ("open_committed_cents", "open_committed_cents"),
)
