"""Morning snowmaking summary: water, service, and windows.

Negative when a source runs low or service is overdue, so the
morning check can gate on the exit code alone.
"""

from __future__ import annotations

from datetime import timedelta

from ridgeward import records, snowmaking_common, timeutil
from ridgeward.snow_service import overdue_service
from ridgeward.snow_sources import list_sources
from ridgeward.snow_windows import window_report


def summary(conn: records.Connection, *, as_of: str | None = None) -> dict[str, object]:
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
