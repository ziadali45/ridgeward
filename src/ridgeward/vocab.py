"""Controlled vocabularies for the patrol domain.

These tuples are the single home for every enumerated value stored in the
database. The CLI choices, the validators, and the documentation all read
from here so they cannot drift apart. Forecast, scheduling, and asset
vocabularies are defined in ``vocab_ops`` and re-exported below, so this
module stays the one namespace every call site reads.
"""

from __future__ import annotations

from ridgeward.vocab_ops import ASSET_STATUSES as ASSET_STATUSES
from ridgeward.vocab_ops import AVALANCHE_PROBLEM_TYPES as AVALANCHE_PROBLEM_TYPES
from ridgeward.vocab_ops import BULLETIN_STATUSES as BULLETIN_STATUSES
from ridgeward.vocab_ops import BULLETIN_TRANSITIONS as BULLETIN_TRANSITIONS
from ridgeward.vocab_ops import COMPASS_ASPECTS as COMPASS_ASPECTS
from ridgeward.vocab_ops import DANGER_LABELS as DANGER_LABELS
from ridgeward.vocab_ops import DANGER_TRENDS as DANGER_TRENDS
from ridgeward.vocab_ops import DEPRECIATION_METHODS as DEPRECIATION_METHODS
from ridgeward.vocab_ops import ELEVATION_BANDS as ELEVATION_BANDS
from ridgeward.vocab_ops import EVIDENCE_KINDS as EVIDENCE_KINDS
from ridgeward.vocab_ops import EVIDENCE_LOOKBACK_HOURS as EVIDENCE_LOOKBACK_HOURS
from ridgeward.vocab_ops import FORECAST_REGION_STATUSES as FORECAST_REGION_STATUSES
from ridgeward.vocab_ops import MAX_ASSET_COST_CENTS as MAX_ASSET_COST_CENTS
from ridgeward.vocab_ops import MAX_BULLETIN_HOURS as MAX_BULLETIN_HOURS
from ridgeward.vocab_ops import MAX_PLAN_DAYS as MAX_PLAN_DAYS
from ridgeward.vocab_ops import MAX_PROBLEMS_PER_BULLETIN as MAX_PROBLEMS_PER_BULLETIN
from ridgeward.vocab_ops import MAX_USEFUL_LIFE_MONTHS as MAX_USEFUL_LIFE_MONTHS
from ridgeward.vocab_ops import MAX_WARRANTY_MONTHS as MAX_WARRANTY_MONTHS
from ridgeward.vocab_ops import PLAN_REJECTION_CATEGORIES as PLAN_REJECTION_CATEGORIES
from ridgeward.vocab_ops import PLAN_SLOT_STATUSES as PLAN_SLOT_STATUSES
from ridgeward.vocab_ops import PLAN_STATUSES as PLAN_STATUSES
from ridgeward.vocab_ops import PLAN_TRANSITIONS as PLAN_TRANSITIONS
from ridgeward.vocab_ops import PROBLEM_LIKELIHOODS as PROBLEM_LIKELIHOODS
from ridgeward.vocab_ops import PURCHASE_ORDER_STATUSES as PURCHASE_ORDER_STATUSES
from ridgeward.vocab_ops import PURCHASE_ORDER_TRANSITIONS as PURCHASE_ORDER_TRANSITIONS
from ridgeward.vocab_ops import RECALL_SEVERITIES as RECALL_SEVERITIES
from ridgeward.vocab_ops import RECALL_STATUSES as RECALL_STATUSES
from ridgeward.vocab_ops import REQUIREMENT_STATUSES as REQUIREMENT_STATUSES
from ridgeward.vocab_ops import (
    REST_DEFAULT_MAX_CONSECUTIVE_DAYS as REST_DEFAULT_MAX_CONSECUTIVE_DAYS,
)
from ridgeward.vocab_ops import REST_DEFAULT_MAX_HOURS_7D as REST_DEFAULT_MAX_HOURS_7D
from ridgeward.vocab_ops import REST_DEFAULT_MIN_HOURS as REST_DEFAULT_MIN_HOURS
from ridgeward.vocab_ops import REST_RULE_SCOPES as REST_RULE_SCOPES
from ridgeward.vocab_ops import SCHEDULE_AVAILABILITY_KINDS as SCHEDULE_AVAILABILITY_KINDS
from ridgeward.vocab_ops import SCHEDULE_BLOCKING_PRIORITIES as SCHEDULE_BLOCKING_PRIORITIES
from ridgeward.vocab_ops import SCHEDULE_PRIORITIES as SCHEDULE_PRIORITIES
from ridgeward.vocab_ops import SCHEDULE_PRIORITY_RANK as SCHEDULE_PRIORITY_RANK
from ridgeward.vocab_ops import SCHEDULE_ROLES as SCHEDULE_ROLES
from ridgeward.vocab_ops import WARRANTY_STATUSES as WARRANTY_STATUSES
from ridgeward.vocab_ops import WARRANTY_TRANSITIONS as WARRANTY_TRANSITIONS
from ridgeward.vocab_ops import WEEKDAY_CODES as WEEKDAY_CODES

MEMBER_ROLES = ("patroller", "medic", "dispatcher", "lead", "candidate")
MEMBER_STATUSES = ("active", "leave", "inactive")

CERTIFICATION_KINDS = (
    "patrol",
    "first_aid",
    "advanced_medical",
    "avalanche_level_1",
    "avalanche_level_2",
    "rope_rescue",
    "lift_evacuation",
    "dispatch",
)

ZONE_KINDS = ("trail", "lift", "bowl", "road", "building", "terrain_park")
ZONE_DIFFICULTIES = ("green", "blue", "black", "double_black", "unrated")
ZONE_STATUSES = ("open", "hold", "closed")

SHIFT_STATUSES = ("planned", "confirmed", "completed", "cancelled")
ASSIGNMENT_ROLES = ("lead", "patroller", "medic", "dispatcher")
ASSIGNMENT_STATUSES = ("assigned", "confirmed", "declined", "completed", "no_show")

# Certifications a member must hold, valid on the shift date, to take a role.
ROLE_REQUIRED_CERTIFICATIONS: dict[str, tuple[str, ...]] = {
    "lead": ("patrol", "first_aid"),
    "patroller": ("patrol",),
    "medic": ("first_aid", "advanced_medical"),
    "dispatcher": ("dispatch",),
}

INCIDENT_SEVERITIES = ("minor", "moderate", "serious", "critical")
INCIDENT_STATUSES = ("reported", "dispatched", "on_scene", "transporting", "resolved", "cancelled")
# The incident state machine. Terminal states map to the empty tuple.
INCIDENT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "reported": ("dispatched", "cancelled"),
    "dispatched": ("on_scene", "cancelled"),
    "on_scene": ("transporting", "resolved", "cancelled"),
    "transporting": ("resolved", "cancelled"),
    "resolved": (),
    "cancelled": (),
}
INCIDENT_MECHANISMS = (
    "fall",
    "collision",
    "medical",
    "avalanche",
    "lift_incident",
    "lost_person",
    "equipment_failure",
    "other",
)

EQUIPMENT_KINDS = (
    "toboggan",
    "aed",
    "oxygen",
    "radio",
    "splint_kit",
    "avalanche_kit",
    "rope_kit",
    "snowmobile",
    "backboard",
    "first_aid_kit",
)
EQUIPMENT_STATUSES = ("in_service", "out_of_service", "retired")
CHECK_RESULTS = ("pass", "fail")
# Days between routine checks, by equipment kind.
EQUIPMENT_CHECK_INTERVAL_DAYS: dict[str, int] = {
    "toboggan": 30,
    "aed": 30,
    "oxygen": 30,
    "radio": 90,
    "splint_kit": 90,
    "avalanche_kit": 90,
    "rope_kit": 180,
    "snowmobile": 30,
    "backboard": 180,
    "first_aid_kit": 30,
}

OBSERVATION_KINDS = ("weather", "avalanche", "snowpack")
DANGER_LEVELS = (1, 2, 3, 4, 5)

CLOSURE_STATUSES = ("active", "lifted")
CLOSURE_REASONS = (
    "avalanche_risk",
    "weather",
    "maintenance",
    "incident",
    "grooming",
    "competition",
    "other",
)

TEAM_KINDS = ("patrol", "rescue", "medical", "avalanche", "search", "lift")
TEAM_STATUSES = ("active", "standby", "off_duty", "disbanded")
TEAM_MEMBER_ROLES = ("lead", "medic", "patroller", "rope_tech", "searcher", "driver")
TEAM_MEMBER_STATUSES = ("active", "removed")
# Certifications a member must hold, valid on the joining date, per team role.
TEAM_ROLE_REQUIRED_CERTIFICATIONS: dict[str, tuple[str, ...]] = {
    "lead": ("patrol", "first_aid"),
    "medic": ("first_aid", "advanced_medical"),
    "patroller": ("patrol",),
    "rope_tech": ("rope_rescue", "first_aid"),
    "searcher": ("patrol",),
    "driver": ("patrol",),
}

DISPATCH_STATUSES = ("assigned", "en_route", "on_scene", "returning", "completed", "cancelled")
DISPATCH_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "assigned": ("en_route", "cancelled"),
    "en_route": ("on_scene", "cancelled"),
    "on_scene": ("returning", "completed", "cancelled"),
    "returning": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}
OPEN_DISPATCH_STATUSES = ("assigned", "en_route", "on_scene", "returning")

MUTUAL_AID_KINDS = ("personnel", "equipment", "medical", "air_support", "search_dogs", "other")
MUTUAL_AID_STATUSES = ("requested", "approved", "declined", "arrived", "completed", "cancelled")
MUTUAL_AID_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "requested": ("approved", "declined", "cancelled"),
    "approved": ("arrived", "cancelled"),
    "arrived": ("completed", "cancelled"),
    "declined": (),
    "completed": (),
    "cancelled": (),
}

AGE_BANDS = ("child", "teen", "adult", "senior", "unknown")
TRIAGE_CATEGORIES = ("immediate", "delayed", "minimal", "expectant")
PATIENT_STATUSES = ("under_care", "transported", "handed_over", "released", "deceased")
PATIENT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "under_care": ("transported", "handed_over", "released", "deceased"),
    "transported": ("handed_over", "deceased"),
    "handed_over": (),
    "released": (),
    "deceased": (),
}
ASSESSMENT_KINDS = ("primary", "secondary", "reassessment")
TREATMENT_KINDS = (
    "oxygen",
    "splint",
    "bandage",
    "iv_access",
    "medication",
    "warming",
    "spinal_precaution",
    "airway",
    "cpr",
    "other",
)
TRANSPORT_MODES = ("toboggan", "snowmobile", "ambulance", "helicopter", "walk_out", "other")
HANDOVER_DESTINATIONS = ("base_clinic", "hospital", "ambulance_crew", "air_crew", "family", "other")
# Plausible vital-sign ranges. Values outside are refused, never clamped:
# a mistyped pulse of 720 must fail loudly, not become 250.
VITAL_RANGES: dict[str, tuple[int, int]] = {
    "breathing_rate": (0, 80),
    "pulse": (0, 250),
    "spo2": (0, 100),
    "systolic_bp": (30, 300),
    "diastolic_bp": (20, 200),
    "temperature_tenths_c": (250, 450),
    "gcs": (3, 15),
    "pain_score": (0, 10),
    "glucose_mg_dl": (10, 1000),
}

CONTROL_PATH_STATUSES = ("active", "retired")
CONTROL_METHODS = ("hand_charge", "remote_system", "ski_cut", "cornice_drop", "other")
MISSION_STATUSES = ("planned", "in_progress", "completed", "aborted")
MISSION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("in_progress", "aborted"),
    "in_progress": ("completed", "aborted"),
    "completed": (),
    "aborted": (),
}
MISSION_RESULTS = ("no_release", "small_release", "large_release", "partial_release", "unknown")
MATERIAL_KINDS = ("control_charge", "detonator", "booster", "fuse", "remote_unit_battery", "other")
MOVEMENT_KINDS = ("received", "issued", "used", "returned", "destroyed", "adjusted")
# Sign each movement kind applies to stock on hand. "adjusted" carries its
# own signed quantity (stocktake correction) and is handled separately.
MOVEMENT_SIGNS: dict[str, int] = {
    "received": 1,
    "issued": -1,
    "used": -1,
    "returned": 1,
    "destroyed": -1,
}

EVAC_PLAN_STATUSES = ("active", "retired")
EVAC_EVENT_STATUSES = ("in_progress", "completed", "cancelled")
EVAC_EVENT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "in_progress": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}

SEARCH_STATUSES = ("planning", "active", "suspended", "completed", "cancelled")
SEARCH_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planning": ("active", "cancelled"),
    "active": ("suspended", "completed", "cancelled"),
    "suspended": ("active", "completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}
SEARCH_AREA_STATUSES = ("pending", "assigned", "searching", "cleared", "excluded")
SEARCH_AREA_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "pending": ("assigned", "excluded"),
    "assigned": ("searching", "pending", "excluded"),
    "searching": ("cleared", "assigned"),
    "cleared": (),
    "excluded": (),
}
SEARCH_METHODS = ("grid", "contour", "trail", "water", "air", "canine", "probe_line", "other")
CLUE_KINDS = ("track", "clothing", "equipment", "sighting", "sound", "signal", "other")
CLUE_SIGNIFICANCE = ("low", "medium", "high")

ATTENDANCE_STATUSES = ("registered", "attended", "absent", "excused")
SIGNOFF_RESULTS = ("pass", "fail")
AVAILABILITY_KINDS = ("time_off", "unavailable")
# Availability kinds that block shift assignment.
BLOCKING_AVAILABILITY_KINDS = ("time_off", "unavailable")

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
