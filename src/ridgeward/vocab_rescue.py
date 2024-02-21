"""Avalanche control, evacuation, and search vocabularies.

Control missions, material movements, evacuation events, and
search areas state their enumerated values here; ``vocab``
re-exports every name so call sites keep one namespace.
"""

from __future__ import annotations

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
