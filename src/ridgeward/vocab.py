"""Controlled vocabularies for the patrol domain.

These tuples are the single home for every enumerated value stored in the
database. The CLI choices, the validators, and the documentation all read
from here so they cannot drift apart. Forecast, scheduling, and asset vocabularies are defined in
``vocab_ops`` and field-operations vocabularies in ``vocab_field``;
both are re-exported below, so this module stays the one namespace
every call site reads.
"""

from __future__ import annotations

from ridgeward.vocab_field import ALERT_KINDS as ALERT_KINDS
from ridgeward.vocab_field import ALERT_SEVERITIES as ALERT_SEVERITIES
from ridgeward.vocab_field import ALERT_STATUSES as ALERT_STATUSES
from ridgeward.vocab_field import ALERT_TRANSITIONS as ALERT_TRANSITIONS
from ridgeward.vocab_field import ASPECTS as ASPECTS
from ridgeward.vocab_field import BILLABLE_SERVICES as BILLABLE_SERVICES
from ridgeward.vocab_field import CAMPAIGN_STATUSES as CAMPAIGN_STATUSES
from ridgeward.vocab_field import CAMPAIGN_THEMES as CAMPAIGN_THEMES
from ridgeward.vocab_field import CHANNEL_PURPOSES as CHANNEL_PURPOSES
from ridgeward.vocab_field import CHANNEL_STATUSES as CHANNEL_STATUSES
from ridgeward.vocab_field import COLD_ALERT_C as COLD_ALERT_C
from ridgeward.vocab_field import COLD_CRITICAL_C as COLD_CRITICAL_C
from ridgeward.vocab_field import COMMAND_POST_STATUSES as COMMAND_POST_STATUSES
from ridgeward.vocab_field import COMMAND_POST_TRANSITIONS as COMMAND_POST_TRANSITIONS
from ridgeward.vocab_field import COMMAND_ROLES as COMMAND_ROLES
from ridgeward.vocab_field import FLIGHT_KINDS as FLIGHT_KINDS
from ridgeward.vocab_field import FLIGHT_LEG_KINDS as FLIGHT_LEG_KINDS
from ridgeward.vocab_field import FLIGHT_MAX_WIND_KPH as FLIGHT_MAX_WIND_KPH
from ridgeward.vocab_field import FLIGHT_MIN_CEILING_M as FLIGHT_MIN_CEILING_M
from ridgeward.vocab_field import FLIGHT_MIN_VISIBILITY_M as FLIGHT_MIN_VISIBILITY_M
from ridgeward.vocab_field import FLIGHT_STATUSES as FLIGHT_STATUSES
from ridgeward.vocab_field import FLIGHT_TRANSITIONS as FLIGHT_TRANSITIONS
from ridgeward.vocab_field import GRAIN_TYPES as GRAIN_TYPES
from ridgeward.vocab_field import GROOMING_PATTERNS as GROOMING_PATTERNS
from ridgeward.vocab_field import GROOMING_STATUSES as GROOMING_STATUSES
from ridgeward.vocab_field import GROOMING_TRANSITIONS as GROOMING_TRANSITIONS
from ridgeward.vocab_field import HEAVY_SNOWFALL_CM as HEAVY_SNOWFALL_CM
from ridgeward.vocab_field import HOIST_MAX_LOAD_KG as HOIST_MAX_LOAD_KG
from ridgeward.vocab_field import INSPECTION_ACTIONS as INSPECTION_ACTIONS
from ridgeward.vocab_field import INVOICE_STATUSES as INVOICE_STATUSES
from ridgeward.vocab_field import INVOICE_TRANSITIONS as INVOICE_TRANSITIONS
from ridgeward.vocab_field import LANDING_ZONE_STATUSES as LANDING_ZONE_STATUSES
from ridgeward.vocab_field import LANDING_ZONE_SURFACES as LANDING_ZONE_SURFACES
from ridgeward.vocab_field import LAYER_HARDNESS as LAYER_HARDNESS
from ridgeward.vocab_field import LOW_BATTERY_PCT as LOW_BATTERY_PCT
from ridgeward.vocab_field import MAINTENANCE_KINDS as MAINTENANCE_KINDS
from ridgeward.vocab_field import MAINTENANCE_STATUSES as MAINTENANCE_STATUSES
from ridgeward.vocab_field import MAX_PARTY_SIZE as MAX_PARTY_SIZE
from ridgeward.vocab_field import OBJECTIVE_PRIORITIES as OBJECTIVE_PRIORITIES
from ridgeward.vocab_field import OBJECTIVE_STATUSES as OBJECTIVE_STATUSES
from ridgeward.vocab_field import PAYMENT_METHODS as PAYMENT_METHODS
from ridgeward.vocab_field import PERIOD_STATUSES as PERIOD_STATUSES
from ridgeward.vocab_field import PERIOD_TRANSITIONS as PERIOD_TRANSITIONS
from ridgeward.vocab_field import PERMIT_STATUSES as PERMIT_STATUSES
from ridgeward.vocab_field import PERMIT_TRANSITIONS as PERMIT_TRANSITIONS
from ridgeward.vocab_field import RADIO_CHECK_RESULTS as RADIO_CHECK_RESULTS
from ridgeward.vocab_field import RADIO_LOG_KINDS as RADIO_LOG_KINDS
from ridgeward.vocab_field import RATE_UNITS as RATE_UNITS
from ridgeward.vocab_field import RECOGNITION_TIERS as RECOGNITION_TIERS
from ridgeward.vocab_field import RESOURCE_KINDS as RESOURCE_KINDS
from ridgeward.vocab_field import RESOURCE_ORDER_STATUSES as RESOURCE_ORDER_STATUSES
from ridgeward.vocab_field import RESOURCE_ORDER_TRANSITIONS as RESOURCE_ORDER_TRANSITIONS
from ridgeward.vocab_field import SHORT_HAUL_MAX_LOAD_KG as SHORT_HAUL_MAX_LOAD_KG
from ridgeward.vocab_field import SIGN_CONDITIONS as SIGN_CONDITIONS
from ridgeward.vocab_field import SIGN_KINDS as SIGN_KINDS
from ridgeward.vocab_field import SIGN_STATUSES as SIGN_STATUSES
from ridgeward.vocab_field import STABILITY_RESULTS as STABILITY_RESULTS
from ridgeward.vocab_field import STABILITY_TEST_KINDS as STABILITY_TEST_KINDS
from ridgeward.vocab_field import STATION_STATUSES as STATION_STATUSES
from ridgeward.vocab_field import TRAILHEAD_STATUSES as TRAILHEAD_STATUSES
from ridgeward.vocab_field import VEHICLE_KINDS as VEHICLE_KINDS
from ridgeward.vocab_field import VEHICLE_STATUSES as VEHICLE_STATUSES
from ridgeward.vocab_field import VOLUNTEER_ACTIVITIES as VOLUNTEER_ACTIVITIES
from ridgeward.vocab_field import VOLUNTEER_STATUSES as VOLUNTEER_STATUSES
from ridgeward.vocab_field import WEEKDAYS as WEEKDAYS
from ridgeward.vocab_field import WIND_ALERT_KPH as WIND_ALERT_KPH
from ridgeward.vocab_field import WIND_CRITICAL_KPH as WIND_CRITICAL_KPH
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
