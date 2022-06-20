"""Facilities vocabularies: buildings, systems, work, inspections.

Kept apart from ``vocab`` so the facilities area owns its controlled
values in one place. Money is exact USD cents everywhere; percentages
are integer basis points, never floats.
"""

from __future__ import annotations

FACILITY_KINDS = ("lodge", "patrol_hut", "workshop", "garage", "lift_station", "storage")
FACILITY_STATUSES = ("open", "restricted", "closed")
# Why a facility was forced out of ``open`` by a safety rule rather
# than by hand; recovery only lifts a restriction it imposed itself.
RESTRICTION_CRITICAL_SYSTEM = "critical_system_failure"
RESTRICTION_FIRE_INSPECTION = "failed_fire_inspection"
MAX_CAPACITY = 100_000

SYSTEM_KINDS = ("heating", "water", "electrical", "fire_alarm", "generator", "septic")
# Critical systems: a failed service restricts the facility, because
# losing heat, water, power distribution, or fire detection makes a
# mountain building unsafe to occupy. Generator and septic failures
# are serious but do not by themselves restrict occupancy.
CRITICAL_SYSTEM_KINDS = ("heating", "water", "electrical", "fire_alarm")
SYSTEM_STATUSES = ("operational", "degraded", "out_of_service", "retired")
SERVICE_RESULTS = ("passed", "failed")
MIN_SERVICE_INTERVAL_DAYS = 1
MAX_SERVICE_INTERVAL_DAYS = 3650

WORK_CATEGORIES = ("repair", "maintenance", "safety", "cleaning", "upgrade", "follow_up")
WORK_PRIORITIES = ("low", "normal", "high", "urgent")
WORK_STATUSES = ("open", "in_progress", "blocked", "done", "cancelled")
OPEN_WORK_STATUSES = ("open", "in_progress", "blocked")
WORK_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("in_progress", "blocked", "done", "cancelled"),
    "in_progress": ("open", "blocked", "done", "cancelled"),
    "blocked": ("open", "in_progress", "cancelled"),
    "done": (),
    "cancelled": (),
}
# Aging buckets for open work, as (label, oldest age in days or None).
AGING_BUCKETS: tuple[tuple[str, int | None], ...] = (
    ("0_7", 7),
    ("8_30", 30),
    ("31_90", 90),
    ("91_plus", None),
)

INSPECTION_KINDS = ("fire", "structural", "electrical", "general")
INSPECTION_RESULTS = ("pass", "fail")
MAX_FINDINGS = 10_000

CONTRACTOR_TRADES = (
    "plumbing",
    "electrical",
    "hvac",
    "roofing",
    "general",
    "fire_safety",
    "other",
)
CONTRACTOR_STATUSES = ("active", "inactive", "suspended")
DEFAULT_INSURANCE_WINDOW_DAYS = 30
MAX_INSURANCE_WINDOW_DAYS = 3650

# One work order or service visit may cost at most this many cents
# ($10,000,000); larger figures are data-entry errors, not budgets.
MAX_COST_CENTS = 1_000_000_000
