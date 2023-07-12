"""Snowmaking analytics: efficiency, endurance, and adherence.

Completed runs carry exact water, energy, and depth; these reports
turn them into per-gun and per-source quality numbers without
inventing a conversion the register does not state.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from ridgeward import ops_analytics_common as oc

_COMPLETED = "r.status = 'completed' AND r.actual_started_at IS NOT NULL"


def snow_gun_efficiency(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
    max_litres_per_cm: int | None = None,
) -> dict[str, object]:
    """Water and energy per centimetre of snow, per gun.

    Depth is what the hill keeps, so efficiency divides by it: a
    gun burning more than ``max_litres_per_cm`` litres for each
    centimetre needs attention, and a gun with runs but no measured
    depth reports null rates instead of dividing by zero.
    """
    start, end = oc.window(from_on, to_on)
    ceiling = oc.bounded(
        max_litres_per_cm, "max_litres_per_cm", default=10000, minimum=1, maximum=1000000
    )
    bounds = (oc.stamp(start), oc.stamp(start), oc.stamp(end), oc.stamp(end))
    rows = conn.execute(
        "SELECT g.code AS gun_code, g.status AS gun_status, COUNT(r.id) AS runs, "
        "COALESCE(SUM(r.water_litres), 0) AS water_litres, "
        "COALESCE(SUM(r.energy_kwh_x10), 0) AS energy_kwh_x10, "
        "COALESCE(SUM(r.snow_depth_cm), 0) AS snow_depth_cm "
        "FROM snow_guns g LEFT JOIN snow_runs r ON r.gun_id = g.id "
        f"AND {_COMPLETED} AND (? IS NULL OR date(r.actual_started_at) >= ?) "
        "AND (? IS NULL OR date(r.actual_started_at) <= ?) "
        "WHERE g.status != 'retired' GROUP BY g.id ORDER BY g.code",
        bounds,
    ).fetchall()
    guns: list[dict[str, object]] = []
    attention = 0
    for row in rows:
        water, depth = int(row["water_litres"]), int(row["snow_depth_cm"])
        per_cm = oc.scaled_x100(water, depth)
        flagged = per_cm is not None and per_cm > ceiling * 100
        attention += 1 if flagged else 0
        guns.append(
            {
                "gun_code": str(row["gun_code"]),
                "gun_status": str(row["gun_status"]),
                "runs": int(row["runs"]),
                "water_litres": water,
                "energy_kwh_x10": int(row["energy_kwh_x10"]),
                "snow_depth_cm": depth,
                "litres_per_cm_x100": per_cm,
                "kwh_per_cm_x100": oc.scaled_x100(int(row["energy_kwh_x10"]), depth * 10),
                "needs_attention": flagged,
            }
        )
    return {
        "from_on": oc.stamp(start),
        "to_on": oc.stamp(end),
        "max_litres_per_cm": ceiling,
        "guns": guns,
        "attention": attention,
    }
