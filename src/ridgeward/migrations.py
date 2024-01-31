"""Append-only schema migrations, assembled from per-era modules.

Migrations are never edited after release; a schema change is a new entry
in the current era module. The store checks contiguity (1, 2, 3, ...)
before applying anything, and each migration runs inside the same
transaction as its version bump.
"""

from __future__ import annotations

from ridgeward.migrations_asset import ASSET_MIGRATIONS
from ridgeward.migrations_auth import AUTH_MIGRATIONS
from ridgeward.migrations_banquet import BANQUET_MIGRATIONS
from ridgeward.migrations_command import COMMAND_MIGRATIONS
from ridgeward.migrations_core import CORE_MIGRATIONS
from ridgeward.migrations_debrief import DEBRIEF_MIGRATIONS
from ridgeward.migrations_dining import DINING_MIGRATIONS
from ridgeward.migrations_events import EVENTS_MIGRATIONS
from ridgeward.migrations_facilities import FACILITIES_MIGRATIONS
from ridgeward.migrations_field import FIELD_MIGRATIONS
from ridgeward.migrations_field_late import FIELD_LATE_MIGRATIONS
from ridgeward.migrations_fleet import FLEET_MIGRATIONS
from ridgeward.migrations_forecast import FORECAST_MIGRATIONS
from ridgeward.migrations_guest import GUEST_MIGRATIONS
from ridgeward.migrations_journal import JOURNAL_MIGRATIONS
from ridgeward.migrations_k9 import K9_MIGRATIONS
from ridgeward.migrations_kids import KIDS_MIGRATIONS
from ridgeward.migrations_lifts import LIFTS_MIGRATIONS
from ridgeward.migrations_lodge import LODGE_MIGRATIONS
from ridgeward.migrations_loyalty import LOYALTY_MIGRATIONS
from ridgeward.migrations_ops import OPS_MIGRATIONS
from ridgeward.migrations_ops_late import OPS_LATE_MIGRATIONS
from ridgeward.migrations_parking import PARKING_MIGRATIONS
from ridgeward.migrations_retail import RETAIL_MIGRATIONS
from ridgeward.migrations_schedule import SCHEDULE_MIGRATIONS
from ridgeward.migrations_school import SCHOOL_MIGRATIONS
from ridgeward.migrations_snowmaking import SNOWMAKING_MIGRATIONS
from ridgeward.migrations_spa import SPA_MIGRATIONS
from ridgeward.migrations_terrain import TERRAIN_MIGRATIONS
from ridgeward.migrations_ticketing import TICKETING_MIGRATIONS
from ridgeward.migrations_tour import TOUR_MIGRATIONS
from ridgeward.migrations_wellness import WELLNESS_MIGRATIONS

MIGRATIONS: tuple[tuple[int, str], ...] = (
    CORE_MIGRATIONS
    + OPS_MIGRATIONS
    + OPS_LATE_MIGRATIONS
    + FIELD_MIGRATIONS
    + FIELD_LATE_MIGRATIONS
    + COMMAND_MIGRATIONS
    + FORECAST_MIGRATIONS
    + SCHEDULE_MIGRATIONS
    + ASSET_MIGRATIONS
    + JOURNAL_MIGRATIONS
    + TERRAIN_MIGRATIONS
    + DEBRIEF_MIGRATIONS
    + WELLNESS_MIGRATIONS
    + SNOWMAKING_MIGRATIONS
    + FACILITIES_MIGRATIONS
    + K9_MIGRATIONS
    + AUTH_MIGRATIONS
    + TICKETING_MIGRATIONS
    + LIFTS_MIGRATIONS
    + SCHOOL_MIGRATIONS
    + EVENTS_MIGRATIONS
    + GUEST_MIGRATIONS
    + DINING_MIGRATIONS
    + PARKING_MIGRATIONS
    + RETAIL_MIGRATIONS
    + TOUR_MIGRATIONS
    + KIDS_MIGRATIONS
    + SPA_MIGRATIONS
    + FLEET_MIGRATIONS
    + LODGE_MIGRATIONS
    + BANQUET_MIGRATIONS
    + LOYALTY_MIGRATIONS
)

SCHEMA_VERSION = MIGRATIONS[-1][0]
