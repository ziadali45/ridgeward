"""Fleet workshop cost report, split from ``fleet_reports``.

Fuel consumption stays there; settled spend per vehicle --
service completions, closed work-order parts and labour,
and fuel, with open-order commitments stated separately --
reads on its own over the shared windowed-report envelope.
"""

from __future__ import annotations

import sqlite3

from ridgeward.fleet_reports import windowed_report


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


cost_report = windowed_report(
    _cost_vehicles,
    ("settled_cents", "settled_cents"),
    ("open_committed_cents", "open_committed_cents"),
)
