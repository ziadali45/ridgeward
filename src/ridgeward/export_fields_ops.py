"""Operations export field tuples: snow, facilities, dogs, lifts.

Split from ``export_fields``: the guest and commerce tuples
live in ``export_fields_guest`` and the patrol record tuples
stay in ``export_fields``; these operations registers state
their import contract here. ``export_fields`` re-exports
every name, so exporters and importers keep one import.
"""

from __future__ import annotations

from ridgeward.records_core import field_tuple

# Snowmaking register exports carry the inputs plus earned status.
# Only a ready gun imports back: running is earned by a run, the
# maintenance hold by open critical service, and retirement is
# terminal. A source imports with its level as recorded. Runs are
# workflow outcomes and never import.
SNOWGUN_FIELDS: tuple[str, ...] = field_tuple(
    "code name zone_code kind status rated_flow_lpm installed_on notes"
)

SNOWSOURCE_FIELDS: tuple[str, ...] = field_tuple(
    "code name capacity_litres level_litres refill_lpm low_level_pct notes"
)

SNOWRUN_FIELDS: tuple[str, ...] = field_tuple(
    "code gun_code zone_code source_code operator_code window_code status "
    "starts_at ends_at planned_water_litres wet_bulb_c_x10 water_litres "
    "energy_kwh_x10 snow_depth_cm notes"
)

# Facility register exports likewise: only an open facility imports
# back, because restricted and closed can be safety holds with a
# recorded reason. Contractors import as registered. Work orders are
# workflow outcomes and never import.
FACILITY_FIELDS: tuple[str, ...] = field_tuple(
    "code name kind status capacity zone_code opened_on notes"
)

WORKORDER_FIELDS: tuple[str, ...] = field_tuple(
    "code facility_code title category priority status requested_by_code "
    "assigned_member_code contractor_code opened_on due_on "
    "estimated_cost_cents actual_cost_cents completed_on notes"
)

CONTRACTOR_FIELDS: tuple[str, ...] = field_tuple(
    "code name trade email phone insurance_expires_on status notes"
)

# Dog exports carry the register inputs plus earned status. Only a
# training or resting dog imports back: operational is gated on a
# valid avalanche-search certification and retirement is terminal.
# Deployments are incident workflow outcomes and never import.
DOG_FIELDS: tuple[str, ...] = field_tuple("code name breed born_on sex status handler_code notes")

DEPLOYMENT_FIELDS: tuple[str, ...] = field_tuple(
    "code dog_code incident_code handler_code deployed_at returned_at "
    "outcome area_searched_m2 notes"
)

# Lift, school, and ticketing register exports carry the register
# inputs plus status. Operating, maintenance, and closed lifts are
# earned through checks, inspections, defects, and the operating
# day; a rented item through a rental; retired lesson and ticket
# products and non-active instructors through their status commands.
# Import refuses to fabricate any of those: only a standby lift, an
# active instructor or product, and an available item import back.
# A gate has no earned state, so it imports open or closed as
# recorded.
LIFT_FIELDS: tuple[str, ...] = field_tuple(
    "code zone_code name kind status capacity_per_hour length_m vertical_m "
    "carriers wind_limit_kmh installed_on notes"
)

INSTRUCTOR_FIELDS: tuple[str, ...] = field_tuple(
    "code member_code cert_level languages disciplines status notes"
)

LESSON_PRODUCT_FIELDS: tuple[str, ...] = field_tuple(
    "code name kind discipline duration_minutes max_students price_cents "
    "cancel_fee_pct status notes"
)

RENTAL_ITEM_FIELDS: tuple[str, ...] = field_tuple("code kind size status daily_rate_cents notes")

TICKET_PRODUCT_FIELDS: tuple[str, ...] = field_tuple(
    "code name kind validity_days points price_cents age_band min_age max_age "
    "zone_code refund_cutoff_on status notes"
)

GATE_FIELDS: tuple[str, ...] = field_tuple(
    "code zone_code name points_cost duplicate_window_minutes status notes"
)
