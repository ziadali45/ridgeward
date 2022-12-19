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

from ridgeward import fleet, fleet_common as fc
from ridgeward import timeutil
from ridgeward.errors import ValidationError


def _window(from_on: str | None, to_on: str | None) -> tuple[str | None, str | None]:
    start = timeutil.format_date(timeutil.parse_date(from_on, "from_on")) if from_on else None
    end = timeutil.format_date(timeutil.parse_date(to_on, "to_on")) if to_on else None
    if start and end and end < start:
        raise ValidationError(
            f"to_on {end} precedes from_on {start}", code="window_backwards"
        )
    return start, end


def fuel_report(
    conn: sqlite3.Connection,
    *,
    vehicle_code: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Per-vehicle fuel totals and exact consumption over a window."""
    start, end = _window(from_on, to_on)
    vehicle_pk = fc.num(fleet.get_vehicle(conn, vehicle_code), "id") if vehicle_code else None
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
        hour_readings = [int(row["engine_hours"]) for row in fills if row["engine_hours"] is not None]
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
                    fc.ratio_round(burned_tenths * 1000, distance_km)
                    if distance_km > 0
                    else None
                ),
            }
        )
    return {
        "from_on": start,
        "to_on": end,
        "vehicles": vehicles,
        "total_litres_tenths": sum(int(v["litres_tenths"]) for v in vehicles),
        "total_cost_cents": sum(int(v["cost_cents"]) for v in vehicles),
    }
