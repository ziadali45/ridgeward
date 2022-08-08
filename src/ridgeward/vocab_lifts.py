"""Lift-operations vocabularies: register, checks, defects, running.

Units are exact integers everywhere: capacity is people per hour,
length and vertical are whole metres, wind is whole kilometres per
hour, downtime is whole minutes, and availability is hundredths of a
percent (``availability_pct_x100``; 9875 means 98.75 percent), computed
with round-half-up integer division, never floats.

A lift earns ``operating`` only through the daily open command: a
passing pre-operation check that day, a current passing inspection,
and no open critical defect. Manual status moves never enter
``operating`` and never leave it; closing the day, a critical defect,
a failed critical check item, or a failed inspection is what stops a
running lift. ``retired`` is terminal.
"""

from __future__ import annotations

LIFT_KINDS = ("chairlift", "gondola", "tbar", "magic_carpet")
LIFT_STATUSES = ("operating", "standby", "maintenance", "closed", "retired")
# Manual moves only. Entering operating is the open command's job;
# leaving it is the close command's, or a safety stop's.
LIFT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "operating": (),
    "standby": ("maintenance", "closed", "retired"),
    "maintenance": ("standby", "closed", "retired"),
    "closed": ("standby", "maintenance", "retired"),
    "retired": (),
}
# Register bounds: a magic carpet still carries hundreds an hour, and
# no lift here outruns a detachable gondola's design throughput.
MIN_CAPACITY_PER_HOUR = 100
MAX_CAPACITY_PER_HOUR = 6_000
MIN_LENGTH_M = 20
MAX_LENGTH_M = 8_000
MAX_VERTICAL_M = 2_000
MIN_CARRIERS = 1
MAX_CARRIERS = 400
# Wind limit per lift in km/h: below 20 nothing would ever open on a
# ridge, above 120 no carrier should be on the line at all.
MIN_WIND_LIMIT_KMH = 20
MAX_WIND_LIMIT_KMH = 120
DEFAULT_WIND_LIMIT_KMH = 60
MAX_WIND_KMH = 250

# The daily pre-operation checklist, in walk order. Critical items
# stop the lift opening that day when they fail; the rest are recorded
# and reported but do not block. Every check must answer every item
# exactly once, so a skipped item can never read as a pass.
CHECK_ITEMS: tuple[tuple[str, bool], ...] = (
    ("cable", True),
    ("brakes", True),
    ("grips", True),
    ("towers", True),
    ("loading_area", True),
    ("unloading_area", False),
    ("signage", False),
    ("communication", False),
)
CHECK_ITEM_NAMES = tuple(name for name, _critical in CHECK_ITEMS)
CRITICAL_CHECK_ITEMS = tuple(name for name, critical in CHECK_ITEMS if critical)
CHECK_RESULTS = ("pass", "fail")

# Defects: severity decides whether the lift stops. A critical defect
# forces maintenance (stopping a running lift and closing its day);
# resolving the last open critical returns a maintenance lift to
# standby, from where the daily gates decide about operating.
DEFECT_SEVERITIES = ("low", "normal", "high", "critical")
DEFECT_SEVERITY_RANK: dict[str, int] = {"critical": 0, "high": 1, "normal": 2, "low": 3}
DEFECT_STATUSES = ("open", "in_progress", "resolved")
DEFECT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("in_progress", "resolved"),
    "in_progress": ("resolved",),
    "resolved": (),
}
DEFECT_OPEN_STATUSES = ("open", "in_progress")

# Periodic inspections. The next due date is exact days after the
# inspection date (monthly 30, annual 365) so due arithmetic never
# depends on month lengths. An overdue or failed latest inspection
# blocks operating; a failed inspection closes the lift until a
# passing one returns it to standby (or maintenance, if a critical
# defect is open).
INSPECTION_KINDS = ("monthly", "annual")
INSPECTION_INTERVAL_DAYS: dict[str, int] = {"monthly": 30, "annual": 365}
INSPECTION_RESULTS = ("pass", "fail")
INSPECTION_STATES = ("current", "overdue", "failed", "never")

# Operating days and wind holds. One open day per lift, one active
# hold per day; holds are the downtime the reports measure.
OPERATION_STATUSES = ("open", "closed")
MAX_OPERATION_MINUTES = 20 * 60
