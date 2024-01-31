"""Field-operations vocabularies: telemetry, snowpack, grooming,
fleet, radio, billing, volunteers, and safety campaigns.

Defined here and re-exported by ``vocab``, which stays the one
namespace every call site reads.
"""

from __future__ import annotations

# Weather-station telemetry and threshold alerts.
STATION_STATUSES = ("active", "maintenance", "retired")
ALERT_KINDS = ("high_wind", "extreme_cold", "low_battery", "heavy_snowfall")
ALERT_SEVERITIES = ("watch", "warning", "critical")
ALERT_STATUSES = ("open", "acknowledged", "resolved")
ALERT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("acknowledged", "resolved"),
    "acknowledged": ("resolved",),
    "resolved": (),
}
# Thresholds that raise an alert from a single reading. Wind and cold
# escalate with severity; battery and snowfall are operational warnings.
WIND_ALERT_KPH = 80
WIND_CRITICAL_KPH = 110
COLD_ALERT_C = -25
COLD_CRITICAL_C = -35
LOW_BATTERY_PCT = 20
HEAVY_SNOWFALL_CM = 30

# Snowpack profiles.
ASPECTS = ("north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest")
LAYER_HARDNESS = ("fist", "four_finger", "one_finger", "pencil", "knife", "ice")
GRAIN_TYPES = ("new_snow", "rounded", "faceted", "depth_hoar", "surface_hoar", "melt_crust", "ice")
STABILITY_TEST_KINDS = ("compression", "extended_column", "propagation_saw", "rutschblock")
STABILITY_RESULTS = ("no_fracture", "fracture_no_propagation", "propagation", "collapse")

# Trail grooming operations.
GROOMING_STATUSES = ("planned", "in_progress", "completed", "cancelled")
GROOMING_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("in_progress", "cancelled"),
    "in_progress": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}
GROOMING_PATTERNS = ("corduroy", "classic_track", "skate_lane", "mogul_maintenance", "reset")
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

# Snowcat and vehicle fleet.
VEHICLE_KINDS = ("snowcat", "snowmobile", "atv", "truck", "loader")
VEHICLE_STATUSES = ("in_service", "maintenance", "out_of_service", "retired")
MAINTENANCE_KINDS = ("service", "inspection", "repair", "track", "hydraulics", "safety_check")
MAINTENANCE_STATUSES = ("scheduled", "completed", "cancelled")

# Radio communications.
CHANNEL_PURPOSES = ("patrol", "dispatch", "avalanche", "lift", "emergency", "general")
CHANNEL_STATUSES = ("active", "restricted", "retired")
RADIO_LOG_KINDS = ("routine", "emergency", "check", "announcement", "medical")
RADIO_CHECK_RESULTS = ("clear", "weak", "unreachable")

# Incident cost recovery, exact USD cents.
BILLABLE_SERVICES = ("rescue", "transport", "treatment", "search", "lift_evacuation", "equipment")
RATE_UNITS = ("hour", "trip", "day", "item", "flat")
INVOICE_STATUSES = ("draft", "issued", "partially_paid", "paid", "void")
INVOICE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("issued", "void"),
    "issued": ("partially_paid", "paid", "void"),
    "partially_paid": ("paid",),
    "paid": (),
    "void": (),
}
PAYMENT_METHODS = ("card", "cash", "transfer", "insurance", "waived")

# Volunteer patrol program.
VOLUNTEER_STATUSES = ("applicant", "active", "inactive", "suspended")
VOLUNTEER_ACTIVITIES = (
    "patrol_support",
    "lift_line",
    "education",
    "events",
    "trail_work",
    "office",
)
RECOGNITION_TIERS = ((200, "gold"), (100, "silver"), (40, "bronze"))

# Safety campaigns and signage inspections.
CAMPAIGN_THEMES = ("speed", "tree_wells", "avalanche_awareness", "helmet", "alcohol", "boundaries")
CAMPAIGN_STATUSES = ("planned", "active", "completed", "cancelled")
SIGN_KINDS = ("warning", "closure", "direction", "education", "boundary")
SIGN_CONDITIONS = ("good", "faded", "damaged", "missing", "obscured")
SIGN_STATUSES = ("in_place", "needs_repair", "removed")
INSPECTION_ACTIONS = ("none", "cleaned", "repaired", "replaced", "removed")

# Incident command system: posts, roles, periods, resource orders.
COMMAND_POST_STATUSES = ("planned", "active", "demobilized")
COMMAND_POST_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("active", "demobilized"),
    "active": ("demobilized",),
    "demobilized": (),
}
COMMAND_ROLES = (
    "incident_commander",
    "operations",
    "planning",
    "logistics",
    "safety_officer",
    "liaison",
    "public_information",
    "finance",
)
PERIOD_STATUSES = ("planned", "active", "closed")
PERIOD_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("active", "closed"),
    "active": ("closed",),
    "closed": (),
}
OBJECTIVE_PRIORITIES = ("low", "normal", "high", "critical")
OBJECTIVE_STATUSES = ("open", "met", "dropped")
RESOURCE_KINDS = ("personnel", "equipment", "aircraft", "supplies", "vehicles")
RESOURCE_ORDER_STATUSES = ("requested", "approved", "ordered", "filled", "cancelled")
RESOURCE_ORDER_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "requested": ("approved", "cancelled"),
    "approved": ("ordered", "filled", "cancelled"),
    "ordered": ("filled", "cancelled"),
    "filled": (),
    "cancelled": (),
}

# Helicopter operations: landing zones, flight requests, hoist legs.
LANDING_ZONE_SURFACES = ("snow", "ice", "gravel", "grass", "paved", "rock")
LANDING_ZONE_STATUSES = ("active", "restricted", "closed")
FLIGHT_KINDS = ("medevac", "rescue", "recon", "supply", "training")
FLIGHT_STATUSES = (
    "requested",
    "approved",
    "launched",
    "completed",
    "declined",
    "cancelled",
)
FLIGHT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "requested": ("approved", "declined", "cancelled"),
    "approved": ("launched", "cancelled"),
    "launched": ("completed",),
    "completed": (),
    "declined": (),
    "cancelled": (),
}
FLIGHT_LEG_KINDS = ("hoist", "short_haul", "landing", "hover", "ferry")
# Weather minima for approval and per-leg load limits, in the open so a
# refusal can cite the exact number that failed.
FLIGHT_MAX_WIND_KPH = 60
FLIGHT_MIN_VISIBILITY_M = 800
FLIGHT_MIN_CEILING_M = 300
HOIST_MAX_LOAD_KG = 270
SHORT_HAUL_MAX_LOAD_KG = 450

# Backcountry permits and trailhead registers.
TRAILHEAD_STATUSES = ("open", "restricted", "closed")
PERMIT_STATUSES = ("issued", "active", "returned", "overdue", "cancelled")
PERMIT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "issued": ("active", "cancelled"),
    "active": ("returned", "overdue"),
    "overdue": ("returned",),
    "returned": (),
    "cancelled": (),
}
MAX_PARTY_SIZE = 12
