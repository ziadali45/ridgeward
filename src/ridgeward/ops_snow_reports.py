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


def snow_source_endurance(
    conn: sqlite3.Connection, *, as_of: str | None = None, lookback_days: int | None = None
) -> dict[str, object]:
    """Days each water source lasts at its recent draw, net of refill.

    Recent draw is completed-run water over the lookback window;
    refill offsets it litre for litre. A source whose net draw is
    zero or negative never empties at that rate and reports null
    days; ``attention`` counts sources under three days or already
    below their low-level mark.
    """
    day = oc.as_of_day(as_of)
    lookback = oc.bounded(lookback_days, "lookback_days", default=7, minimum=1, maximum=90)
    since = day - timedelta(days=lookback - 1)
    rows = conn.execute(
        "SELECT s.code AS source_code, s.capacity_litres, s.level_litres, "
        "s.refill_lpm, s.low_level_pct, "
        "(SELECT COALESCE(SUM(r.water_litres), 0) FROM snow_runs r "
        "WHERE r.source_id = s.id AND r.status = 'completed' "
        "AND date(r.actual_started_at) BETWEEN ? AND ?) AS drawn_litres "
        "FROM snow_sources s ORDER BY s.code",
        (since.isoformat(), day.isoformat()),
    ).fetchall()
    sources: list[dict[str, object]] = []
    attention = 0
    for row in rows:
        capacity, level = int(row["capacity_litres"]), int(row["level_litres"])
        drawn = int(row["drawn_litres"])
        refill_per_day = int(row["refill_lpm"]) * 1440
        net_daily_x100 = oc.scaled_x100(drawn, lookback)
        net = (net_daily_x100 or 0) - refill_per_day * 100
        days_x10 = oc.scaled_x100(level * 10, net) if net > 0 else None
        level_pct = oc.pct_x100(level, capacity)
        low = level_pct is not None and level_pct < int(row["low_level_pct"]) * 100
        flagged = low or (days_x10 is not None and days_x10 < 30)
        attention += 1 if flagged else 0
        sources.append(
            {
                "source_code": str(row["source_code"]),
                "capacity_litres": capacity,
                "level_litres": level,
                "level_pct_x100": level_pct,
                "drawn_litres": drawn,
                "refill_litres_per_day": refill_per_day,
                "net_draw_litres_per_day_x100": net,
                "days_remaining_x10": days_x10,
                "below_low_level": low,
                "needs_attention": flagged,
            }
        )
    return {
        "as_of": day.isoformat(),
        "lookback_days": lookback,
        "sources": sources,
        "attention": attention,
    }


def snow_plan_adherence(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Planned versus actual start, duration, and water per gun.

    Averages are signed and exact: a gun that habitually starts
    late, runs long, or overdraws its planned water shows the drift
    in minutes and percent. ``attention`` counts guns whose average
    water variance exceeds a quarter of plan in either direction.
    """
    start, end = oc.window(from_on, to_on)
    bounds = (oc.stamp(start), oc.stamp(start), oc.stamp(end), oc.stamp(end))
    rows = conn.execute(
        "SELECT g.code AS gun_code, COUNT(r.id) AS runs, "
        "SUM((CAST(strftime('%s', r.actual_started_at) AS INTEGER) "
        "- CAST(strftime('%s', r.starts_at) AS INTEGER)) / 60) AS start_delay_minutes, "
        "SUM((CAST(strftime('%s', r.actual_ended_at) AS INTEGER) "
        "- CAST(strftime('%s', r.actual_started_at) AS INTEGER)) / 60 "
        "- (CAST(strftime('%s', r.ends_at) AS INTEGER) "
        "- CAST(strftime('%s', r.starts_at) AS INTEGER)) / 60) "
        "AS duration_variance_minutes, "
        "COALESCE(SUM(r.planned_water_litres), 0) AS planned_water_litres, "
        "COALESCE(SUM(r.water_litres), 0) AS water_litres "
        "FROM snow_guns g JOIN snow_runs r ON r.gun_id = g.id "
        f"AND {_COMPLETED} AND r.actual_ended_at IS NOT NULL "
        "AND (? IS NULL OR date(r.actual_started_at) >= ?) "
        "AND (? IS NULL OR date(r.actual_started_at) <= ?) "
        "GROUP BY g.id ORDER BY g.code",
        bounds,
    ).fetchall()
    guns: list[dict[str, object]] = []
    attention = 0
    for row in rows:
        runs = int(row["runs"])
        planned, actual = int(row["planned_water_litres"]), int(row["water_litres"])
        variance = oc.pct_x100(actual - planned, planned)
        flagged = variance is not None and abs(variance) > 2500
        attention += 1 if flagged else 0
        guns.append(
            {
                "gun_code": str(row["gun_code"]),
                "runs": runs,
                "avg_start_delay_minutes_x100": oc.scaled_x100(
                    int(row["start_delay_minutes"]), runs
                ),
                "avg_duration_variance_minutes_x100": oc.scaled_x100(
                    int(row["duration_variance_minutes"]), runs
                ),
                "planned_water_litres": planned,
                "water_litres": actual,
                "water_variance_pct_x100": variance,
                "needs_attention": flagged,
            }
        )
    return {
        "from_on": oc.stamp(start),
        "to_on": oc.stamp(end),
        "guns": guns,
        "attention": attention,
    }


def snow_wetbulb_bands(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Efficiency by wet-bulb band, so marginal nights price themselves.

    Bands split at -8, -5, and -2 degrees. The warmest band is the
    expensive one: ``attention`` counts its runs when its litres
    per centimetre run at least half again the coldest band's.
    """
    start, end = oc.window(from_on, to_on)
    bounds = (oc.stamp(start), oc.stamp(start), oc.stamp(end), oc.stamp(end))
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
    return {
        "from_on": oc.stamp(start),
        "to_on": oc.stamp(end),
        "bands": bands,
        "attention": attention,
    }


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
    return {
        "as_of": day.isoformat(),
        "idle_threshold_days": threshold,
        "guns": guns,
        "attention": attention,
    }
