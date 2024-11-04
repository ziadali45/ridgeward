"""Operational metrics collection and Prometheus rendering.

Split from ``observability``: counting register states for
the metrics endpoint and rendering them as Prometheus text;
logging, health, and error tracking stay there."""

from __future__ import annotations

import sqlite3

from ridgeward import __version__, timeutil
from ridgeward.dashboard_stay import (
    BANQUET_MILESTONES_OVERDUE_SQL,
    LODGE_HOUSEKEEPING_OVERDUE_SQL,
    LOYALTY_POINTS_EXPIRING_SOON_SQL,
    LOYALTY_SUSPENDED_BALANCE_SQL,
)
from ridgeward.dashboard_visitor import (
    FLEET_SERVICE_OVERDUE_SQL,
    FLEET_WORK_OPEN_SQL,
    KIDS_UNNOTIFIED_TODAY_SQL,
    SPA_POOLS_WITHOUT_CHECK_SQL,
)
from ridgeward.observability_tables import METRIC_TABLES
from ridgeward.store_migrations import table_names


def _table_counts(conn: sqlite3.Connection) -> dict[str, int]:
    """Row count per metric table that exists in this database.

    A database mid-migration may lack newer tables; those
    are absent from the counts rather than reported as zero.
    """
    existing = table_names(conn)
    counts: dict[str, int] = {}
    for table in METRIC_TABLES:
        if table in existing:
            row = conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()
            counts[table] = int(row["n"])
    return counts


def metrics(conn: sqlite3.Connection) -> dict[str, object]:
    """Row counts and open-work gauges for dashboards and alerting."""
    counts = _table_counts(conn)
    gauges_row = conn.execute(
        "SELECT "
        "(SELECT COUNT(*) FROM incidents WHERE status IN "
        "  ('reported','dispatched','on_scene','transporting')) AS open_incidents, "
        "(SELECT COUNT(*) FROM members WHERE status = 'active') AS active_members, "
        "(SELECT COUNT(*) FROM zones WHERE status = 'closed') AS closed_zones, "
        "(SELECT COUNT(*) FROM equipment WHERE status = 'out_of_service') "
        "  AS equipment_out_of_service, "
        "(SELECT COUNT(*) FROM closures WHERE status = 'active') AS active_closures, "
        "(SELECT COUNT(*) FROM boundary_segments WHERE status = 'needs_repair') "
        "  AS segments_needs_repair, "
        "(SELECT COUNT(*) FROM debrief_actions "
        "  WHERE status IN ('open', 'in_progress')) AS debrief_actions_open, "
        "(SELECT COUNT(*) FROM stand_downs WHERE status = 'active' "
        "  AND starts_on <= date('now') AND ends_on >= date('now')) "
        "  AS standdowns_active, "
        "(SELECT COUNT(*) FROM error_events "
        "  WHERE at >= datetime('now', '-7 days')) AS error_events_7d, "
        "(SELECT COUNT(*) FROM error_events "
        "  WHERE at >= datetime('now', '-1 day')) AS error_events_24h, "
        "(SELECT COUNT(*) FROM error_events WHERE code = 'internal_error' "
        "  AND at >= datetime('now', '-7 days')) AS internal_errors_7d, "
        "(SELECT COUNT(*) FROM snow_guns WHERE status = 'running') AS snow_guns_running, "
        "(SELECT COUNT(*) FROM facilities WHERE status = 'closed') AS facilities_closed, "
        "(SELECT COUNT(*) FROM work_orders "
        "  WHERE status IN ('open', 'in_progress', 'blocked')) AS work_orders_open, "
        "(SELECT COUNT(*) FROM k9_dogs WHERE status = 'operational') AS dogs_operational, "
        "(SELECT COUNT(*) FROM lifts WHERE status = 'operating') AS lifts_operating, "
        "(SELECT COUNT(*) FROM rentals WHERE status = 'out' AND due_at < :moment) "
        "  AS rentals_overdue, "
        "(SELECT COUNT(*) FROM ticket_passes WHERE status = 'active' "
        "  AND valid_from <= :today AND valid_until >= :today) AS passes_active, "
        "(SELECT COUNT(*) FROM events WHERE status = 'running') AS events_running, "
        "(SELECT COUNT(*) FROM dining_venues WHERE status = 'open') AS venues_open, "
        "(SELECT COUNT(*) FROM guest_feedback WHERE kind = 'complaint' "
        "  AND status != 'closed') AS complaints_open, "
        "(SELECT COUNT(*) FROM parking_incidents WHERE status = 'open') "
        "  AS parking_incidents_open, "
        "(SELECT COUNT(*) FROM retail_products WHERE status = 'active' "
        "  AND stock_units <= reorder_point) AS low_stock_products, "
        "(SELECT COUNT(*) FROM tour_departures WHERE date(starts_at) = :today "
        "  AND status = 'weather_hold') AS tour_weather_holds_today, "
        f"{KIDS_UNNOTIFIED_TODAY_SQL}, "
        f"{SPA_POOLS_WITHOUT_CHECK_SQL}, "
        f"{FLEET_WORK_OPEN_SQL}, "
        f"{FLEET_SERVICE_OVERDUE_SQL}, "
        f"{LODGE_HOUSEKEEPING_OVERDUE_SQL}, "
        f"{BANQUET_MILESTONES_OVERDUE_SQL}, "
        f"{LOYALTY_POINTS_EXPIRING_SOON_SQL}, "
        f"{LOYALTY_SUSPENDED_BALANCE_SQL}",
        {
            "moment": timeutil.now_stamp(),
            "today": timeutil.format_date(timeutil.today_utc()),
        },
    ).fetchone()
    return {
        "version": __version__,
        "generated_at": timeutil.now_stamp(),
        "table_counts": counts,
        "gauges": {
            key: int(gauges_row[key])
            for key in (
                "open_incidents",
                "active_members",
                "closed_zones",
                "equipment_out_of_service",
                "active_closures",
                "segments_needs_repair",
                "debrief_actions_open",
                "standdowns_active",
                "error_events_7d",
                "error_events_24h",
                "internal_errors_7d",
                "snow_guns_running",
                "facilities_closed",
                "work_orders_open",
                "dogs_operational",
                "lifts_operating",
                "rentals_overdue",
                "passes_active",
                "events_running",
                "venues_open",
                "complaints_open",
                "parking_incidents_open",
                "low_stock_products",
                "tour_weather_holds_today",
                "kids_unnotified_incidents_today",
                "spa_pools_open_without_check",
                "fleet_work_orders_open",
                "fleet_service_overdue",
                "lodge_housekeeping_overdue",
                "banquet_milestones_overdue",
                "loyalty_points_expiring_soon",
                "loyalty_suspended_balance_points",
            )
        },
    }


def render_prometheus(payload: dict[str, object]) -> str:
    """Render metrics in Prometheus text exposition format.

    Gauges only: table row counts and open-work gauges, each with HELP
    and TYPE lines so a scraper can ingest them without a mapping file.
    """
    lines: list[str] = []
    counts = payload["table_counts"]
    if isinstance(counts, dict):
        lines.append("# HELP ridgeward_table_rows Rows in each Ridgeward table.")
        lines.append("# TYPE ridgeward_table_rows gauge")
        for table in sorted(counts):
            lines.append(f'ridgeward_table_rows{{table="{table}"}} {counts[table]}')
    gauges = payload["gauges"]
    if isinstance(gauges, dict):
        for name in sorted(gauges):
            lines.append(f"# HELP ridgeward_{name} Open-work gauge: {name}.")
            lines.append(f"# TYPE ridgeward_{name} gauge")
            lines.append(f"ridgeward_{name} {gauges[name]}")
    return "\n".join(lines) + "\n"
