"""Vehicle and groomer fleet vocabularies.

The base register (vehicles, one-off maintenance, fuel) predates
this area; these vocabularies cover the workshop layer on top of
it: recurring service schedules measured in exact engine hours
and kilometres, work orders whose parts and labour settle to the
cent and the minute, daily inspections whose item severities gate
whether a vehicle may return to service, tyre and track wear in
tenths of a millimetre, operator licences per vehicle kind, and
timed operator assignments that never double-book a person or a
machine.

``in_service`` is earned, not declared: moving a vehicle back into
service requires a completed passing daily inspection inside the
validity window and no unresolved critical defect on the latest
completed inspection. Completing an inspection with a critical
defect pulls an in-service vehicle out of service in the same
transaction, so the stored status never claims a readiness the
inspection record contradicts. A work order closes only when its
parts and its labour are both accounted for -- recorded lines, or
an explicit none declaration for the side that genuinely had
none -- so a closed order always explains its exact total.
"""

from __future__ import annotations

from ridgeward.vocab import VEHICLE_KINDS as VEHICLE_KINDS

# Recurring service kinds: the workshop calendar for cats and sleds.
SERVICE_KINDS = (
    "engine_oil",
    "hydraulics",
    "track_tension",
    "coolant",
    "brakes",
    "annual_safety",
    "grease",
    "filters",
)
SERVICE_STATUSES = ("active", "retired")
# A schedule is due soon inside this many hours or kilometres of
# its interval boundary, and overdue past it; either measure can
# trip the flag on its own, whichever the machine reaches first.
SERVICE_DUE_SOON_HOURS = 25
SERVICE_DUE_SOON_KM = 500
MAX_INTERVAL_HOURS = 10_000
MAX_INTERVAL_KM = 200_000

WORK_PRIORITIES = ("low", "normal", "high", "critical")
WORK_STATUSES = ("open", "closed", "cancelled")
MAX_PART_QUANTITY = 10_000
MAX_UNIT_CENTS = 100_000_000
MAX_LABOUR_MINUTES = 100_000
MAX_RATE_CENTS_PER_HOUR = 1_000_000

# The daily check every groomer and sled walks before it rolls.
# Completing an inspection requires every item recorded exactly
# once, pass, fail, or not applicable to that machine.
INSPECTION_ITEMS = (
    "lights",
    "brakes",
    "steering",
    "tracks_or_tyres",
    "fluid_levels",
    "leaks",
    "safety_equipment",
    "radio",
    "blade_or_groomer",
    "cab_glass",
)
INSPECTION_RESULTS = ("pass", "fail", "na")
DEFECT_SEVERITIES = ("none", "minor", "major", "critical")
INSPECTION_STATUSES = ("open", "completed")
# A passing daily check keeps a vehicle eligible to return to
# service on the inspection day and the day after; older than
# that, the check is history, not readiness.
INSPECTION_VALID_DAYS = 1

WEAR_COMPONENTS = ("tyre", "track", "track_pad", "grouser", "blade_edge", "belt")
WEAR_POSITIONS = (
    "front_left",
    "front_right",
    "rear_left",
    "rear_right",
    "left",
    "right",
    "centre",
    "full_set",
)
# Remaining tread or pad depth in tenths of a millimetre. At or
# below the component limit the measurement is critical; within
# this margin above the limit it is worn and wants ordering.
WEAR_WORN_MARGIN_TENTHS_MM = 20
MAX_WEAR_TENTHS_MM = 2_000

LICENCE_STATUSES = ("active", "revoked")
ASSIGNMENT_STATUSES = ("assigned", "released", "cancelled")
# Assignments still holding the operator and the vehicle.
ASSIGNMENT_LIVE_STATUSES = ("assigned",)
MAX_ASSIGNMENT_HOURS = 24

# Fuel consumption is reported scaled by one hundred so litres
# per engine hour and litres per hundred kilometres stay exact
# integers, rounded half up from the logged tenths.
CONSUMPTION_SCALE = 100
