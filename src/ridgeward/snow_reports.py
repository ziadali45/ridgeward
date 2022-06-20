"""Snowmaking reports: production, season totals, utilization, summary.

All aggregates come from completed runs and exact integer columns;
derived rates reuse the same round-half-up integer division as the
run records, so a report never disagrees with the runs under it.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import snowmaking_common, timeutil, validation, vocab_snowmaking
from ridgeward.errors import ValidationError
from ridgeward.snow_service import overdue_service
from ridgeward.snow_sources import list_sources
from ridgeward.snow_windows import window_report

_MINUTES_SQL = (
    "(CAST(strftime('%s', r.actual_ended_at) AS INTEGER) "
    "- CAST(strftime('%s', r.actual_started_at) AS INTEGER)) / 60"
)
_GROUP_KEYS = {"zone": "z.code", "gun": "g.code", "day": "date(r.actual_started_at)"}


def _range_params(from_on: str | None, to_on: str | None) -> tuple[str | None, str | None]:
    start_day, end_day = snowmaking_common.date_range(from_on, to_on)
    return (
        timeutil.format_date(start_day) if start_day else None,
        timeutil.format_date(end_day) if end_day else None,
    )


def _totals_row(row: sqlite3.Row, key: str | None) -> dict[str, object]:
    minutes = int(row["minutes"])
    water = int(row["water_litres"])
    energy = int(row["energy_kwh_x10"])
    totals: dict[str, object] = {
        "runs": int(row["runs"]),
        "minutes": minutes,
        "water_litres": water,
        "energy_kwh_x10": energy,
        "snow_depth_cm": int(row["snow_depth_cm"]),
        "flow_lpm_x10": snowmaking_common.flow_lpm_x10(water, minutes) if minutes else None,
        "kwh_per_m3_x100": snowmaking_common.kwh_per_m3_x100(energy, water),
    }
    if key is not None:
        totals = {"key": key, **totals}
    return totals


def production(
    conn: sqlite3.Connection,
    *,
    by: str = "zone",
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    """Completed production grouped by zone, gun, or start day."""
    grouping = validation.require_choice(by, "by", vocab_snowmaking.PRODUCTION_GROUPINGS)
    start_stamp, end_stamp = _range_params(from_on, to_on)
    rows = conn.execute(
        f"SELECT {_GROUP_KEYS[grouping]} AS group_key, COUNT(*) AS runs, "
        f"COALESCE(SUM({_MINUTES_SQL}), 0) AS minutes, "
        "COALESCE(SUM(r.water_litres), 0) AS water_litres, "
        "COALESCE(SUM(r.energy_kwh_x10), 0) AS energy_kwh_x10, "
        "COALESCE(SUM(r.snow_depth_cm), 0) AS snow_depth_cm "
        "FROM snow_runs r JOIN snow_guns g ON g.id = r.gun_id "
        "JOIN zones z ON z.id = g.zone_id "
        "WHERE r.status = 'completed' "
        "AND (? IS NULL OR date(r.actual_started_at) >= ?) "
        "AND (? IS NULL OR date(r.actual_started_at) <= ?) "
        "GROUP BY group_key ORDER BY group_key",
        (start_stamp,) * 2 + (end_stamp,) * 2,
    ).fetchall()
    return [_totals_row(row, str(row["group_key"])) for row in rows]


def season(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Season totals over completed runs, with a per-kind breakdown."""
    start_stamp, end_stamp = _range_params(from_on, to_on)
    row = conn.execute(
        f"SELECT COUNT(*) AS runs, COALESCE(SUM({_MINUTES_SQL}), 0) AS minutes, "
        "COALESCE(SUM(r.water_litres), 0) AS water_litres, "
        "COALESCE(SUM(r.energy_kwh_x10), 0) AS energy_kwh_x10, "
        "COALESCE(SUM(r.snow_depth_cm), 0) AS snow_depth_cm, "
        "COUNT(DISTINCT r.gun_id) AS guns_used, "
        "COUNT(DISTINCT r.source_id) AS sources_used, "
        "COUNT(DISTINCT g.zone_id) AS zones_covered, "
        "COALESCE(SUM(r.wet_bulb_c_x10), 0) AS wet_bulb_sum, "
        "MIN(r.wet_bulb_c_x10) AS coldest_wet_bulb_c_x10 "
        "FROM snow_runs r JOIN snow_guns g ON g.id = r.gun_id "
        "WHERE r.status = 'completed' "
        "AND (? IS NULL OR date(r.actual_started_at) >= ?) "
        "AND (? IS NULL OR date(r.actual_started_at) <= ?)",
        (start_stamp,) * 2 + (end_stamp,) * 2,
    ).fetchone()
    totals = _totals_row(row, None)
    runs = int(str(totals["runs"]))
    totals["from_on"] = start_stamp
    totals["to_on"] = end_stamp
    totals["guns_used"] = int(row["guns_used"])
    totals["sources_used"] = int(row["sources_used"])
    totals["zones_covered"] = int(row["zones_covered"])
    # Round-half-up on a signed sum: floor((2*sum + n) / 2n).
    totals["avg_wet_bulb_c_x10"] = (
        (2 * int(row["wet_bulb_sum"]) + runs) // (2 * runs) if runs else None
    )
    totals["coldest_wet_bulb_c_x10"] = row["coldest_wet_bulb_c_x10"]
    kind_rows = conn.execute(
        f"SELECT g.kind AS group_key, COUNT(*) AS runs, "
        f"COALESCE(SUM({_MINUTES_SQL}), 0) AS minutes, "
        "COALESCE(SUM(r.water_litres), 0) AS water_litres, "
        "COALESCE(SUM(r.energy_kwh_x10), 0) AS energy_kwh_x10, "
        "COALESCE(SUM(r.snow_depth_cm), 0) AS snow_depth_cm "
        "FROM snow_runs r JOIN snow_guns g ON g.id = r.gun_id "
        "WHERE r.status = 'completed' "
        "AND (? IS NULL OR date(r.actual_started_at) >= ?) "
        "AND (? IS NULL OR date(r.actual_started_at) <= ?) "
        "GROUP BY g.kind ORDER BY g.kind",
        (start_stamp,) * 2 + (end_stamp,) * 2,
    ).fetchall()
    totals["by_kind"] = [
        _totals_row(kind_row, str(kind_row["group_key"])) for kind_row in kind_rows
    ]
    return totals


def utilization(conn: sqlite3.Connection, *, from_on: str, to_on: str) -> list[dict[str, object]]:
    """Per-gun completed minutes as a share of the period, busiest first."""
    start_day, end_day = snowmaking_common.date_range(from_on, to_on)
    if start_day is None or end_day is None:
        raise ValidationError("from_on and to_on are required", code="missing_field")
    period_days = (end_day - start_day).days + 1
    if period_days > 366:
        raise ValidationError("utilization period is at most 366 days", code="interval_too_long")
    period_minutes = period_days * 24 * 60
    rows = conn.execute(
        "SELECT g.code AS gun_code, g.kind AS kind, g.status AS status, "
        "COUNT(r.id) AS runs, "
        f"COALESCE(SUM({_MINUTES_SQL}), 0) AS minutes, "
        "COALESCE(SUM(r.water_litres), 0) AS water_litres "
        "FROM snow_guns g LEFT JOIN snow_runs r ON r.gun_id = g.id "
        "AND r.status = 'completed' "
        "AND date(r.actual_started_at) >= ? AND date(r.actual_started_at) <= ? "
        "GROUP BY g.id ORDER BY g.code",
        (timeutil.format_date(start_day), timeutil.format_date(end_day)),
    ).fetchall()
    guns = [
        {
            "gun_code": row["gun_code"],
            "kind": row["kind"],
            "status": row["status"],
            "runs": int(row["runs"]),
            "run_minutes": int(row["minutes"]),
            "period_minutes": period_minutes,
            "utilization_pct_x10": snowmaking_common.pct_x10(int(row["minutes"]), period_minutes),
            "water_litres": int(row["water_litres"]),
        }
        for row in rows
    ]
    guns.sort(key=lambda gun: (-int(str(gun["run_minutes"])), str(gun["gun_code"])))
    return guns


def summary(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    """Morning snowmaking picture; negative on low water or overdue service."""
    when = snowmaking_common.as_of_date(as_of)
    stamp = timeutil.format_date(when)
    week_ahead = timeutil.format_date(when + timedelta(days=7))
    week_back = timeutil.format_date(when - timedelta(days=7))
    low_sources = list_sources(conn, low_only=True)
    overdue = overdue_service(conn, as_of=stamp)
    recent = conn.execute(
        "SELECT COUNT(*) AS runs, COALESCE(SUM(water_litres), 0) AS water_litres "
        "FROM snow_runs WHERE status = 'completed' "
        "AND date(actual_started_at) > ? AND date(actual_started_at) <= ?",
        (week_back, stamp),
    ).fetchone()
    planned = conn.execute(
        "SELECT COUNT(*) FROM snow_runs WHERE status = 'planned' "
        "AND date(starts_at) >= ? AND date(starts_at) < ?",
        (stamp, week_ahead),
    ).fetchone()
    windows = window_report(conn, as_of=stamp)
    return {
        "as_of": stamp,
        "guns_by_status": snowmaking_common.grouped_counts(
            conn, "SELECT status, COUNT(*) FROM snow_guns GROUP BY status"
        ),
        "runs_by_status": snowmaking_common.grouped_counts(
            conn, "SELECT status, COUNT(*) FROM snow_runs GROUP BY status"
        ),
        "sources_total": int(conn.execute("SELECT COUNT(*) FROM snow_sources").fetchone()[0]),
        "low_sources": [str(source["code"]) for source in low_sources],
        "overdue_service": len(overdue),
        "open_critical_service": int(
            conn.execute(
                "SELECT COUNT(*) FROM snow_service_tasks "
                "WHERE status IN ('open', 'in_progress') AND priority = 'critical'"
            ).fetchone()[0]
        ),
        "planned_runs_next_7d": int(planned[0]),
        "completed_runs_last_7d": int(recent["runs"]),
        "water_litres_last_7d": int(recent["water_litres"]),
        "suitable_windows_upcoming": windows["by_verdict"]["suitable"]
        if isinstance(windows["by_verdict"], dict)
        else 0,
        "attention": len(low_sources) + len(overdue),
    }
