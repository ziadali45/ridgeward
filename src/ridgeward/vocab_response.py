"""Team, dispatch, mutual-aid, patient, and training vocabularies.

The response-side enumerated values stored in the database:
who goes, how a dispatch or mutual-aid request moves, how a
patient is triaged, treated, and handed over, and how training
attendance is recorded. ``vocab`` re-exports these names, so
call sites keep reading one namespace.
"""

from __future__ import annotations

TEAM_KINDS = ("patrol", "rescue", "medical", "avalanche", "search", "lift")
TEAM_STATUSES = ("active", "standby", "off_duty", "disbanded")
TEAM_MEMBER_ROLES = ("lead", "medic", "patroller", "rope_tech", "searcher", "driver")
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


ATTENDANCE_STATUSES = ("registered", "attended", "absent", "excused")
SIGNOFF_RESULTS = ("pass", "fail")
AVAILABILITY_KINDS = ("time_off", "unavailable")
