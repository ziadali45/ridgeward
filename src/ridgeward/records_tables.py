"""Coded-table allowlists, stated as data.

Tables whose rows carry a unique human code. Identifiers cannot
be bound parameters, so a table name spliced into SQL is checked
against this closed allowlist (records.ensure_code_available) or
spliced from the per-area tuples (the metrics allowlist in
observability), never taken from user input.
"""

from __future__ import annotations

# Coded tables of the newest areas, named once: the metrics
# allowlist in observability splices these same tuples instead of
# restating every table name a second time.
DINING_CODE_TABLES = (
    "dining_venues",
    "dining_menus",
    "dining_items",
    "dining_reservations",
    "dining_tabs",
    "dining_ingredients",
)
TOUR_CODE_TABLES = (
    "tour_products",
    "tour_departures",
    "tour_bookings",
    "tour_incidents",
)
KIDS_CODE_TABLES = (
    "kids_rooms",
    "kids_programmes",
    "kids_enrolments",
    "kids_incidents",
)
SPA_CODE_TABLES = (
    "spa_rooms",
    "spa_treatments",
    "spa_therapists",
    "spa_shifts",
    "spa_packages",
    "spa_bookings",
)
LODGE_CODE_TABLES = (
    "lodge_properties",
    "lodge_room_types",
    "lodge_rooms",
    "lodge_rate_seasons",
    "lodge_reservations",
    "lodge_housekeeping_tasks",
)
BANQUET_CODE_TABLES = (
    "banquet_spaces",
    "banquet_packages",
    "banquet_coordinators",
    "banquet_bookings",
    "banquet_milestones",
)
LOYALTY_CODE_TABLES = (
    "loyalty_tiers",
    "loyalty_members",
    "loyalty_rewards",
    "loyalty_campaigns",
    "loyalty_earns",
    "loyalty_redemptions",
)
FLEET_CODE_TABLES = (
    "fleet_service_schedules",
    "fleet_work_orders",
    "fleet_inspections",
    "fleet_licences",
    "fleet_operator_assignments",
)

# Tables whose rows carry a unique human code. Identifiers cannot be bound
# parameters, so the table name is checked against this closed allowlist.
CODE_TABLES = frozenset(
    {
        "members",
        "zones",
        "shifts",
        "incidents",
        "equipment",
        "teams",
        "dispatch_assignments",
        "mutual_aid_requests",
        "patients",
        "control_paths",
        "control_missions",
        "material_stock",
        "evacuation_plans",
        "evacuation_events",
        "search_operations",
        "search_areas",
        "courses",
        "course_sessions",
        "weather_stations",
        "snow_pits",
        "grooming_runs",
        "vehicles",
        "radio_channels",
        "rate_cards",
        "invoices",
        "volunteers",
        "safety_campaigns",
        "signs",
        "command_posts",
        "resource_orders",
        "landing_zones",
        "flight_requests",
        "trailheads",
        "backcountry_permits",
        "forecast_regions",
        "forecast_bulletins",
        "coverage_requirements",
        "schedule_plans",
        "assets",
        "purchase_orders",
        "recall_notices",
        "warranty_claims",
        "boundary_segments",
        "boundary_repairs",
        "terrain_features",
        "feature_closures",
        "debriefs",
        "debrief_actions",
        "stand_downs",
        "snow_guns",
        "snow_sources",
        "snow_windows",
        "snow_runs",
        "snow_service_tasks",
        "facilities",
        "building_systems",
        "contractors",
        "work_orders",
        "facility_inspections",
        "k9_dogs",
        "k9_deployments",
        "ticket_products",
        "ticket_gates",
        "ticket_passes",
        "lifts",
        "lift_defects",
        "school_instructors",
        "lesson_products",
        "lesson_bookings",
        "rental_items",
        "rentals",
        "events",
        "event_entries",
        "event_protests",
        "guest_lost_items",
        "guest_feedback",
        "guest_access_requests",
        "guest_groups",
        "dining_venues",
        "dining_menus",
        "dining_items",
        "dining_reservations",
        "dining_tabs",
        "dining_ingredients",
        "parking_lots",
        "parking_permits",
        "parking_entries",
        "shuttle_routes",
        "shuttle_stops",
        "shuttle_schedules",
        "shuttle_runs",
        "parking_incidents",
        "retail_shops",
        "retail_products",
        "retail_sales",
        "retail_returns",
        "retail_suppliers",
        "retail_purchase_orders",
        *DINING_CODE_TABLES,
        *TOUR_CODE_TABLES,
        *KIDS_CODE_TABLES,
        *SPA_CODE_TABLES,
        *FLEET_CODE_TABLES,
        *LODGE_CODE_TABLES,
        *BANQUET_CODE_TABLES,
        *LOYALTY_CODE_TABLES,
    }
)
