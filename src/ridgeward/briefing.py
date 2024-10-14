"""Morning briefing: one attention list across every operational area.

Each area already knows how to report its own overdue and flagged
work. The briefing is the composition a duty lead reads first: the
terrain sweep, overdue debrief actions, fatigue flags, active
stand-downs, low snowmaking sources and overdue gun service,
overdue facility work and inspections, expired contractor
insurance, overdue vet visits, lifts held in maintenance or closed
with their inspection state and open critical defects, overdue
rentals, refused gate scans, full parking lots and open lot
incidents, low retail stock and overdue purchase orders, tour
departures on weather hold and live bookings without a signed
waiver, kids ratio breaches and unnotified incidents, open spa
pools without an in-range water check and unconfirmed bookings,
overdue fleet service and critical open work orders, overdue
lodge housekeeping and rooms out of service, banquet milestones
and enquiries without a coordinator, loyalty points expiring or
held by suspended and closed members, readiness
counts, and the trailing error-journal total,
flattened into one ordered attention list with the dashboard counts
attached for context. An empty attention list is the only quiet
morning; the handler answers negative whenever it is not empty.
"""

from __future__ import annotations

import sqlite3

from ridgeward import dashboard, error_journal_reports, fatigue, readiness, timeutil
from ridgeward.briefing_sources import sources

# Dashboard keys worth repeating in the briefing header. The full
# dashboard stays one command away; these are the counts a lead
# scans before opening any area report.
_HEADER_KEYS = (
    "active_members",
    "open_zones",
    "closed_zones",
    "open_incidents",
    "equipment_overdue",
    "expired_certifications",
    "forecast_stale_regions",
    "segments_needs_repair",
    "segment_checks_overdue",
    "debrief_actions_overdue",
    "standdowns_active",
    "wellness_flags_today",
    "snow_guns_running",
    "snow_sources_low",
    "facilities_closed",
    "work_orders_overdue",
    "dogs_operational",
    "k9_deployments_open",
    "lifts_operating",
    "lifts_maintenance",
    "lifts_closed",
    "lift_defects_critical_open",
    "instructors_active",
    "bookings_today",
    "rentals_overdue",
    "passes_active",
    "scans_refused_today",
    "events_open",
    "events_running",
    "venues_open",
    "tabs_open",
    "lost_items_unclaimed",
    "complaints_open",
    "sla_overdue",
    "lots_full",
    "vehicles_inside",
    "parking_incidents_open",
    "shops_open",
    "low_stock_products",
    "retail_orders_overdue",
    "tour_departures_today",
    "tour_weather_holds_today",
    "tour_unsigned_bookings_today",
    "kids_rooms_open",
    "kids_enrolled_today",
    "kids_present_today",
    "kids_unnotified_incidents_today",
    "spa_rooms_open",
    "spa_pools_open_without_check",
    "spa_bookings_today",
    "vehicles_in_service",
    "vehicles_out_of_service",
    "fleet_work_orders_open",
    "fleet_service_overdue",
    "lodge_properties_open",
    "lodge_rooms_ready",
    "lodge_arrivals_today",
    "lodge_housekeeping_overdue",
    "banquet_spaces_open",
    "banquet_bookings_today",
    "banquet_enquiries_without_coordinator",
    "banquet_milestones_overdue",
    "loyalty_members_active",
    "loyalty_campaigns_live",
    "loyalty_points_outstanding",
    "loyalty_points_expiring_soon",
)


def morning_briefing(conn: sqlite3.Connection, *, on_date: str | None = None) -> dict[str, object]:
    """Compose the briefing for one date (default: today, UTC)."""
    day = fatigue.report_day(on_date)
    stamp = timeutil.format_date(day)
    attention = [
        {"area": area, "item": str(row.get(item_key, "")), "detail": detail(row)}
        for area, rows, item_key, detail in sources(conn, stamp)
        for row in rows
    ]
    board = dashboard.dashboard(conn)
    errors = error_journal_reports.summary(conn, days=7)
    readiness_counts = readiness.readiness_report(conn, on_date=stamp)["counts"]
    return {
        "on_date": stamp,
        "attention_count": len(attention),
        "attention": attention,
        "header": {key: board.get(key, 0) for key in _HEADER_KEYS},
        "readiness_counts": readiness_counts,
        "error_events_7d": errors["total"],
        "quiet": not attention,
    }
