"""Snowmaking wet-bulb bands and idle-gun reports.

Split from ``ops_snow_reports``: wet-bulb banding and idle
guns read run and gun registers; efficiency, endurance, and
plan adherence stay there."""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import ops_analytics_common as oc
from ridgeward.ops_snow_reports import _COMPLETED


def snow_wetbulb_bands(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Efficiency by wet-bulb band, so marginal nights price themselves.

    Bands split at -8, -5, and -2 degrees. The warmest band is the
    expensive one: ``attention`` counts its runs when its litres
    per centimetre run at least half again the coldest band's.
    """
    start, end = oc.window(from_on, to_on)
    bounds = oc.bounds(start, end)
    rows = conn.execute(
        "SELECT r.wet_bulb_c_x10 AS wet_bulb, r.water_litres, "
        "r.energy_kwh_x10, r.snow_depth_cm FROM snow_runs r "
        f"WHERE {_COMPLETED} AND r.wet_bulb_c_x10 IS NOT NULL "
        "AND (? IS NULL OR date(r.actual_started_at) >= ?) "
        "AND (? IS NULL OR date(r.actual_started_at) <= ?)",
        bounds,
    ).fetchall()
    order = ("below_-8", "-8_to_-5", "-5_to_-2", "above_-2")
    totals = {name: [0, 0, 0, 0] for name in order}
    for row in rows:
        wet = int(row["wet_bulb"])
        name = (
            "below_-8"
            if wet < -80
            else "-8_to_-5"
            if wet < -50
            else "-5_to_-2"
            if wet < -20
            else "above_-2"
        )
        bucket = totals[name]
        bucket[0] += 1
        bucket[1] += int(row["water_litres"] or 0)
        bucket[2] += int(row["energy_kwh_x10"] or 0)
        bucket[3] += int(row["snow_depth_cm"] or 0)
    bands: list[dict[str, object]] = []
    for name in order:
        runs, water, energy, depth = totals[name]
        bands.append(
            {
                "band": name,
                "runs": runs,
                "water_litres": water,
                "energy_kwh_x10": energy,
                "snow_depth_cm": depth,
                "litres_per_cm_x100": oc.scaled_x100(water, depth),
            }
        )
    cold = bands[0]["litres_per_cm_x100"]
    warm = bands[3]["litres_per_cm_x100"]
    attention = 0
    if isinstance(cold, int) and isinstance(warm, int) and cold > 0 and warm * 2 >= cold * 3:
        attention = int(str(bands[3]["runs"]))
    return oc.windowed(start, end, attention, bands=bands)


def snow_gun_idle(
    conn: sqlite3.Connection, *, as_of: str | None = None, idle_days: int | None = None
) -> dict[str, object]:
    """Ready guns that have not completed a run lately.

    Idle capital hides in a ready status: a non-retired gun whose
    last completed run is at least ``idle_days`` before ``as_of``
    -- or which has never completed one -- needs attention, unless
    it is already in maintenance where idleness is explained.
    """
    day = oc.as_of_day(as_of)
    threshold = oc.bounded(idle_days, "idle_days", default=14, minimum=1, maximum=365)
    rows = conn.execute(
        "SELECT g.code AS gun_code, g.status AS gun_status, "
        "(SELECT MAX(date(r.actual_started_at)) FROM snow_runs r "
        "WHERE r.gun_id = g.id AND r.status = 'completed') AS last_run_on, "
        "(SELECT COUNT(*) FROM snow_runs r WHERE r.gun_id = g.id "
        "AND r.status = 'completed') AS completed_runs "
        "FROM snow_guns g WHERE g.status != 'retired' ORDER BY g.code"
    ).fetchall()
    guns: list[dict[str, object]] = []
    attention = 0
    for row in rows:
        last = row["last_run_on"]
        idle = (day - date.fromisoformat(str(last))).days if last else None
        flagged = row["gun_status"] != "maintenance" and (idle is None or idle >= threshold)
        attention += 1 if flagged else 0
        guns.append(
            {
                "gun_code": str(row["gun_code"]),
                "gun_status": str(row["gun_status"]),
                "completed_runs": int(row["completed_runs"]),
                "last_run_on": last,
                "idle_days": idle,
                "needs_attention": flagged,
            }
        )
    return oc.dated(day, attention, idle_threshold_days=threshold, guns=guns)
