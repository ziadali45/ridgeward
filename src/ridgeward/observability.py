"""Structured logging, health checks, and operational metrics.

Logs are single-line JSON on stderr so stdout stays clean for command
output and ``--json`` payloads. Log records carry an event name and small
structured fields only: never database contents, patient details, or
credentials. The default level is WARNING; ``--log-level info`` (or
``RIDGEWARD_LOG_LEVEL``) turns on per-command lifecycle events.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import sys
from pathlib import Path

from ridgeward import __version__, timeutil
from ridgeward.config import LOG_LEVELS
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
from ridgeward.errors import ValidationError
from ridgeward.migrations import SCHEMA_VERSION
from ridgeward.records_tables import (
    BANQUET_CODE_TABLES,
    DINING_CODE_TABLES,
    FLEET_CODE_TABLES,
    KIDS_CODE_TABLES,
    LODGE_CODE_TABLES,
    LOYALTY_CODE_TABLES,
    SPA_CODE_TABLES,
    TOUR_CODE_TABLES,
)

# Tables counted by the metrics command. A closed allowlist: table names
# are identifiers and cannot be bound parameters, so they never come from
# user input.
METRIC_TABLES = (
    "members",
    "certifications",
    "zones",
    "shifts",
    "assignments",
    "incidents",
    "incident_events",
    "equipment",
    "equipment_checks",
    "observations",
    "closures",
    "teams",
    "team_members",
    "dispatch_assignments",
    "mutual_aid_requests",
    "patients",
    "assessments",
    "treatments",
    "handovers",
    "control_paths",
    "control_missions",
    "material_stock",
    "material_movements",
    "evacuation_plans",
    "evacuation_events",
    "evacuation_batches",
    "search_operations",
    "search_areas",
    "search_clues",
    "courses",
    "course_sessions",
    "attendance",
    "competency_signoffs",
    "availability_blocks",
    "pay_rates",
    "audit_log",
    "error_events",
    "boundary_segments",
    "boundary_checks",
    "boundary_repairs",
    "terrain_features",
    "feature_inspections",
    "feature_closures",
    "debriefs",
    "debrief_attendees",
    "debrief_lessons",
    "debrief_actions",
    "debrief_action_reviews",
    "wellness_checkins",
    "exposure_logs",
    "stand_downs",
    "snow_guns",
    "snow_sources",
    "snow_source_adjustments",
    "snow_windows",
    "snow_runs",
    "snow_service_tasks",
    "facilities",
    "building_systems",
    "system_services",
    "contractors",
    "work_orders",
    "facility_inspections",
    "k9_dogs",
    "k9_certifications",
    "k9_training_sessions",
    "k9_deployments",
    "k9_vet_visits",
    "k9_weight_logs",
    "ticket_products",
    "ticket_blackouts",
    "ticket_gates",
    "ticket_passes",
    "ticket_sales",
    "ticket_scans",
    "lifts",
    "lift_checks",
    "lift_check_items",
    "lift_defects",
    "lift_inspections",
    "lift_operations",
    "lift_holds",
    "school_instructors",
    "lesson_products",
    "lesson_bookings",
    "lesson_students",
    "rental_items",
    "rentals",
    "rental_damage",
    "events",
    "event_officials",
    "event_entries",
    "event_results",
    "event_protests",
    "guest_lost_items",
    "guest_feedback",
    "guest_access_requests",
    "guest_groups",
    # Every coded dining/tour table is counted; the tuples live in
    # records so the names are stated once, and the uncoded child
    # tables ride along beside them here.
    *DINING_CODE_TABLES,
    "dining_tab_lines",
    "dining_tab_adjustments",
    "dining_tab_payments",
    "dining_stock_movements",
    "dining_roster_shifts",
    "parking_incidents",
    "shuttle_runs",
    "shuttle_schedules",
    "shuttle_stops",
    "shuttle_routes",
    "parking_entries",
    "parking_permits",
    "parking_lots",
    "retail_shops",
    "retail_products",
    "retail_sales",
    "retail_sale_lines",
    "retail_sale_payments",
    "retail_returns",
    "retail_stock_movements",
    "retail_suppliers",
    "retail_purchase_orders",
    "retail_po_lines",
    *TOUR_CODE_TABLES,
    "tour_equipment_issues",
    *KIDS_CODE_TABLES,
    "kids_pickups",
    "kids_carers",
    "kids_attendance",
    *SPA_CODE_TABLES,
    "spa_booking_addons",
    "spa_water_checks",
    *FLEET_CODE_TABLES,
    "fleet_service_completions",
    "fleet_work_parts",
    "fleet_work_labour",
    "fleet_inspection_items",
    "fleet_wear_measurements",
    *LODGE_CODE_TABLES,
    "lodge_folio_charges",
    "lodge_folio_payments",
    *BANQUET_CODE_TABLES,
    "banquet_payments",
    "banquet_menu_lines",
    "banquet_tastings",
    "banquet_vendors",
    "banquet_staffing",
    *LOYALTY_CODE_TABLES,
    "loyalty_redemption_allocations",
)


class JsonLogFormatter(logging.Formatter):
    """Render each record as one JSON object with its structured fields."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "at": timeutil.now_stamp(),
            "level": record.levelname.lower(),
            "logger": record.name,
            "event": record.getMessage(),
        }
        fields = record.__dict__.get("fields")
        if isinstance(fields, dict):
            payload.update(fields)
        if record.exc_info and record.exc_info[0] is not None:
            payload["exception"] = record.exc_info[0].__name__
        return json.dumps(payload, sort_keys=True)


def configure_logging(level_name: str) -> logging.Logger:
    """Configure the ridgeward logger once per process invocation."""
    clean = level_name.strip().lower()
    if clean not in LOG_LEVELS:
        raise ValidationError(
            f"log level must be one of {', '.join(LOG_LEVELS)}, got {level_name!r}",
            code="invalid_choice",
        )
    logger = logging.getLogger("ridgeward")
    logger.setLevel(getattr(logging, clean.upper()))
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonLogFormatter())
    logger.addHandler(handler)
    return logger


def log_event(logger: logging.Logger, level: int, event: str, **fields: object) -> None:
    logger.log(level, event, extra={"fields": fields})


def health(conn: sqlite3.Connection, db_path: Path) -> dict[str, object]:
    """Answer whether the database is usable, with the evidence attached."""
    integrity_rows = conn.execute("PRAGMA integrity_check").fetchall()
    integrity = [str(row[0]) for row in integrity_rows]
    fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    version_row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
    schema_version = int(version_row["value"]) if version_row is not None else 0
    checks = {
        "database_exists": db_path.exists(),
        "integrity_ok": integrity == ["ok"],
        "foreign_keys_ok": len(fk_violations) == 0,
        "schema_current": schema_version == SCHEMA_VERSION,
    }
    healthy = all(checks.values())
    return {
        "error_tracking": _error_tracking(conn),
        "status": "ok" if healthy else "degraded",
        "version": __version__,
        "database": str(db_path),
        "schema_version": schema_version,
        "supported_schema_version": SCHEMA_VERSION,
        "integrity": integrity,
        "foreign_key_violations": len(fk_violations),
        "checks": checks,
    }


def _error_tracking(conn: sqlite3.Connection) -> dict[str, object]:
    """Recent journal evidence for the health answer.

    Status stays about database usability; a spike of internal errors
    is evidence an operator or scraper can alert on without turning
    the container healthcheck into a bug detector. A database too
    damaged to hold the journal still answers, with zeroes.
    """
    present = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'error_events'"
    ).fetchone()
    if present is None:
        return {
            "journal_present": False,
            "events_7d": 0,
            "internal_errors_24h": 0,
            "last_internal_error_at": None,
        }
    row = conn.execute(
        "SELECT (SELECT COUNT(*) FROM error_events "
        "  WHERE at >= datetime('now', '-7 days')) AS events_7d, "
        "(SELECT COUNT(*) FROM error_events WHERE code = 'internal_error' "
        "  AND at >= datetime('now', '-1 day')) AS internal_24h, "
        "(SELECT MAX(at) FROM error_events WHERE code = 'internal_error') AS last_internal"
    ).fetchone()
    return {
        "journal_present": True,
        "events_7d": int(row["events_7d"]),
        "internal_errors_24h": int(row["internal_24h"]),
        "last_internal_error_at": row["last_internal"],
    }


def metrics(conn: sqlite3.Connection) -> dict[str, object]:
    """Row counts and open-work gauges for dashboards and alerting."""
    existing = {
        str(row["name"])
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    counts: dict[str, int] = {}
    for table in METRIC_TABLES:
        if table in existing:
            row = conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()
            counts[table] = int(row["n"])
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
