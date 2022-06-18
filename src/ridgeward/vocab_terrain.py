"""Ski-area boundary and terrain-park vocabularies.

Controlled values for boundary segments, their checks and repairs, and
terrain-park features with inspections and maintenance closures. Kept
apart from ``vocab``/``vocab_ops`` so the terrain area owns its words;
call sites import this module directly as ``vocab_terrain``.
"""

from __future__ import annotations

# Boundary segments: the rope lines, fences, signage, gates, and netting
# that mark where patrolled terrain ends. A segment is ok, needs_repair
# after a failed check, or closed (taken out of service); only a passing
# check returns it to ok, never a manual status flip.
SEGMENT_KINDS = ("rope_line", "fence", "signage", "gate", "netting")
SEGMENT_STATUSES = ("ok", "needs_repair", "closed")
SEGMENT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "ok": ("closed",),
    "needs_repair": ("closed",),
    "closed": ("needs_repair",),
}
# A boundary longer than ten kilometres or checked less often than
# yearly is a data-entry error, not a patrol segment.
MAX_SEGMENT_LENGTH_M = 10_000
MAX_CHECK_INTERVAL_DAYS = 365
DEFAULT_CHECK_INTERVAL_DAYS = 7

CHECK_RESULTS = ("pass", "fail")

# Repair tasks against a segment. Completing one requires the segment's
# latest check to be a pass recorded after the repair opened, and an
# open critical repair holds the segment at needs_repair even when a
# check passes, so a rope line is never signed off over open critical
# work.
REPAIR_PRIORITIES = ("low", "normal", "high", "critical")
REPAIR_PRIORITY_RANK: dict[str, int] = {"critical": 0, "high": 1, "normal": 2, "low": 3}
REPAIR_STATUSES = ("open", "in_progress", "done", "cancelled")
REPAIR_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("in_progress", "done", "cancelled"),
    "in_progress": ("done", "cancelled"),
    "done": (),
    "cancelled": (),
}
REPAIR_OPEN_STATUSES = ("open", "in_progress")

# Terrain-park features live only in terrain_park zones. Retired is
# terminal; maintenance is entered through a closure or by hand and
# left only to closed (pending a passing inspection) or retired, so a
# feature never goes straight from the work crew back to the public.
FEATURE_KINDS = ("jump", "rail", "box", "halfpipe", "quarterpipe", "wallride")
FEATURE_DIFFICULTIES = ("small", "medium", "large", "extra_large")
FEATURE_STATUSES = ("open", "closed", "maintenance", "retired")
FEATURE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("closed", "maintenance", "retired"),
    "closed": ("open", "maintenance", "retired"),
    "maintenance": ("closed", "retired"),
    "retired": (),
}
MAX_FEATURE_SIZE_M = 200

# Inspection cadence per feature kind, in days. Air features (jumps,
# pipes) are checked daily because landings change with the snow;
# metal features hold their shape longer.
FEATURE_INSPECTION_INTERVAL_DAYS: dict[str, int] = {
    "jump": 1,
    "halfpipe": 1,
    "quarterpipe": 2,
    "wallride": 3,
    "rail": 7,
    "box": 7,
}
INSPECTION_RESULTS = ("pass", "fail")
LANDING_CONDITIONS = ("good", "firm", "icy", "rutted", "thin", "damaged")

# Scheduled maintenance closures. Overlapping scheduled/active closures
# for one feature are refused; completing a closure drops the feature
# to closed until a passing inspection reopens it.
CLOSURE_STATUSES = ("scheduled", "active", "completed", "cancelled")
CLOSURE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "scheduled": ("active", "completed", "cancelled"),
    "active": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}
CLOSURE_OPEN_STATUSES = ("scheduled", "active")
