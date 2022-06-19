"""Snowmaking vocabularies: guns, water, windows, runs, and service.

Units are exact integers everywhere so production arithmetic never
drifts: wet-bulb temperature is tenths of a degree Celsius
(``wet_bulb_c_x10``; -35 means -3.5 C), energy is tenths of a
kilowatt-hour (``energy_kwh_x10``), water is whole litres, and snow
depth added is whole centimetres. Derived rates are integer tenths
or hundredths computed with round-half-up integer division, never
floats: ``flow_lpm_x10`` is tenths of a litre per minute and
``kwh_per_m3_x100`` is hundredths of a kilowatt-hour per cubic metre
of water turned into snow.
"""

from __future__ import annotations

# Gun kinds: fan guns throw furthest, lance guns are the tall thin
# sticks along a trail edge, tower guns sit on a fixed mast.
GUN_KINDS = ("fan", "lance", "tower")
# A gun is ready, running (only a started run earns that), in
# maintenance, or retired. Retired is terminal. Manual status moves
# never enter running and never leave it: completing or cancelling
# the run that started the gun is what stops it.
GUN_STATUSES = ("ready", "running", "maintenance", "retired")
GUN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "ready": ("maintenance", "retired"),
    "running": (),
    "maintenance": ("ready", "retired"),
    "retired": (),
}
# Rated flow bounds in litres per minute: below 10 is a garden hose,
# above 2,000 is beyond any single gun this resort would plumb.
MIN_RATED_FLOW_LPM = 10
MAX_RATED_FLOW_LPM = 2_000
# A recorded run may not claim flow above 150 percent of rated: that
# is a meter or transcription error, not production.
MAX_FLOW_RATED_NUM = 3
MAX_FLOW_RATED_DEN = 2

# Water sources (reservoirs, ponds, tanks). A source is low when its
# level is at or below its low_level_pct of capacity.
MAX_CAPACITY_LITRES = 1_000_000_000
MAX_REFILL_LPM = 100_000
DEFAULT_LOW_LEVEL_PCT = 20
ADJUSTMENT_KINDS = ("draw", "refill")

# Weather windows are forecast periods judged for snowmaking. A run
# may only be recorded or completed at a wet bulb of -2.0 C or colder:
# above that the droplets do not freeze before they land.
MAX_RUN_WET_BULB_C_X10 = -20
MIN_WET_BULB_C_X10 = -600
MAX_WET_BULB_C_X10 = 200
MAX_WIND_KMH = 200
MAX_WINDOW_HOURS = 72
# Verdicts: suitable is cold and calm enough for quality snow,
# marginal still freezes but wind drifts it, unsuitable wastes water.
SUITABLE_WET_BULB_C_X10 = -30
SUITABLE_WIND_KMH = 30
MARGINAL_WIND_KMH = 50
WINDOW_VERDICTS = ("suitable", "marginal", "unsuitable")

# Production runs. Planned runs reserve a gun (and optionally a
# weather window); starting one flips the gun to running; completing
# it draws the water from its source and stops the gun; cancelling
# releases the gun without drawing anything. A directly recorded run
# lands already completed for work logged after the fact.
RUN_STATUSES = ("planned", "started", "completed", "cancelled")
RUN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("started", "cancelled"),
    "started": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}
RUN_CONFLICT_STATUSES = ("planned", "started", "completed")
MAX_RUN_HOURS = 24
MAX_WATER_LITRES = 100_000_000
MAX_ENERGY_KWH_X10 = 10_000_000
MAX_SNOW_DEPTH_CM = 200

# Gun service tasks. An open critical task holds its gun in
# maintenance: the gun returns to ready only when the last open
# critical task closes.
SERVICE_PRIORITIES = ("low", "normal", "high", "critical")
SERVICE_PRIORITY_RANK: dict[str, int] = {"critical": 0, "high": 1, "normal": 2, "low": 3}
SERVICE_STATUSES = ("open", "in_progress", "done", "cancelled")
SERVICE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("in_progress", "done", "cancelled"),
    "in_progress": ("done", "cancelled"),
    "done": (),
    "cancelled": (),
}
SERVICE_OPEN_STATUSES = ("open", "in_progress")

PRODUCTION_GROUPINGS = ("zone", "gun", "day")
