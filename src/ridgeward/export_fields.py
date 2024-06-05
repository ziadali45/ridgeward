"""Export field tuples: the import contract, stated once.

Every export kind projects its register rows onto one of these
tuples, and the matching importer reads the same tuple as its
allowed-field list, so an exported file can be edited and imported
back without the two sides drifting. The earned-status reasoning
for each register family sits with its tuple; the rendering and
projection mechanics live in ``exports``.
"""

from __future__ import annotations

from ridgeward.export_fields_guest import BANQUET_COORDINATOR_FIELDS as BANQUET_COORDINATOR_FIELDS
from ridgeward.export_fields_guest import BANQUET_PACKAGE_FIELDS as BANQUET_PACKAGE_FIELDS
from ridgeward.export_fields_guest import BANQUET_SPACE_FIELDS as BANQUET_SPACE_FIELDS
from ridgeward.export_fields_guest import EVENT_FIELDS as EVENT_FIELDS
from ridgeward.export_fields_guest import FLEET_LICENCE_FIELDS as FLEET_LICENCE_FIELDS
from ridgeward.export_fields_guest import FLEET_SERVICE_FIELDS as FLEET_SERVICE_FIELDS
from ridgeward.export_fields_guest import GROUP_FIELDS as GROUP_FIELDS
from ridgeward.export_fields_guest import KIDS_PROGRAMME_FIELDS as KIDS_PROGRAMME_FIELDS
from ridgeward.export_fields_guest import KIDS_ROOM_FIELDS as KIDS_ROOM_FIELDS
from ridgeward.export_fields_guest import LODGE_PROPERTY_FIELDS as LODGE_PROPERTY_FIELDS
from ridgeward.export_fields_guest import LODGE_ROOM_FIELDS as LODGE_ROOM_FIELDS
from ridgeward.export_fields_guest import LODGE_ROOM_TYPE_FIELDS as LODGE_ROOM_TYPE_FIELDS
from ridgeward.export_fields_guest import LODGE_SEASON_FIELDS as LODGE_SEASON_FIELDS
from ridgeward.export_fields_guest import LOST_ITEM_FIELDS as LOST_ITEM_FIELDS
from ridgeward.export_fields_guest import LOT_FIELDS as LOT_FIELDS
from ridgeward.export_fields_guest import LOYALTY_CAMPAIGN_FIELDS as LOYALTY_CAMPAIGN_FIELDS
from ridgeward.export_fields_guest import LOYALTY_MEMBER_FIELDS as LOYALTY_MEMBER_FIELDS
from ridgeward.export_fields_guest import LOYALTY_REWARD_FIELDS as LOYALTY_REWARD_FIELDS
from ridgeward.export_fields_guest import LOYALTY_TIER_FIELDS as LOYALTY_TIER_FIELDS
from ridgeward.export_fields_guest import MENU_ITEM_FIELDS as MENU_ITEM_FIELDS
from ridgeward.export_fields_guest import RETAIL_PRODUCT_FIELDS as RETAIL_PRODUCT_FIELDS
from ridgeward.export_fields_guest import ROUTE_FIELDS as ROUTE_FIELDS
from ridgeward.export_fields_guest import SHOP_FIELDS as SHOP_FIELDS
from ridgeward.export_fields_guest import SPA_ROOM_FIELDS as SPA_ROOM_FIELDS
from ridgeward.export_fields_guest import SPA_THERAPIST_FIELDS as SPA_THERAPIST_FIELDS
from ridgeward.export_fields_guest import SPA_TREATMENT_FIELDS as SPA_TREATMENT_FIELDS
from ridgeward.export_fields_guest import TOUR_PRODUCT_FIELDS as TOUR_PRODUCT_FIELDS
from ridgeward.export_fields_guest import VENUE_FIELDS as VENUE_FIELDS
from ridgeward.records_core import field_tuple

MEMBER_FIELDS = ("code", "name", "role", "status", "phone", "email", "joined_on", "notes")

ZONE_FIELDS = ("code", "name", "kind", "difficulty", "status", "elevation_m", "notes")

EQUIPMENT_FIELDS = ("code", "name", "kind", "zone_code", "serial", "last_checked_on")

TEAM_FIELDS = ("code", "name", "kind", "status", "zone_code", "notes")

COURSE_FIELDS = ("code", "title", "certification_kind", "duration_minutes", "provider")

STATION_FIELDS: tuple[str, ...] = field_tuple(
    "code name zone_code elevation_m status installed_on notes"
)

VEHICLE_FIELDS: tuple[str, ...] = field_tuple(
    "code name kind status odometer_km engine_hours acquired_on notes"
)

VOLUNTEER_FIELDS: tuple[str, ...] = field_tuple(
    "code name email phone joined_on orientation_on waiver_on emergency_contact notes"
)


# Bulletin exports are the public record as published: author and
# reviewer codes, the validity window, and the overall danger with its
# label. Ratings, problems, and evidence stay in the bulletin detail;
# a bulletin is never imported back, because publication is a reviewed
# act, not a row copy.
BULLETIN_FIELDS: tuple[str, ...] = field_tuple(
    "code region_code author_code reviewer_code valid_from valid_until "
    "status headline summary no_problem_statement overall_danger "
    "danger_label supersedes_code superseded_by_code published_at notes"
)

# Requirement weekdays export as the same comma list the CLI accepts,
# so a weekday requirement round-trips through import unchanged; a
# date-range requirement exports empty weekdays with its two dates.
REQUIREMENT_FIELDS: tuple[str, ...] = field_tuple(
    "code zone_code role min_count weekdays starts_on ends_on start_time "
    "end_time priority status notes"
)

# Asset exports carry the register inputs plus lifecycle status. Only
# in-service assets import back: quarantine, retirement, and disposal
# are audited transitions, and import refuses to fabricate them.
ASSET_FIELDS: tuple[str, ...] = field_tuple(
    "code name kind manufacturer model serial_number acquired_on "
    "purchase_cost_cents salvage_cents useful_life_months "
    "depreciation_method warranty_months equipment_code zone_code status "
    "notes"
)

# Terrain exports carry the register inputs plus earned status. Only
# an ok segment / open feature imports back: needs-repair, closed,
# maintenance, and retired are earned through checks, inspections,
# and closures, and import refuses to fabricate them.
SEGMENT_FIELDS: tuple[str, ...] = field_tuple(
    "code zone_code name kind length_m status check_interval_days installed_on notes"
)

FEATURE_FIELDS: tuple[str, ...] = field_tuple(
    "code zone_code name kind difficulty status built_on size_m notes"
)

# Debrief, action, stand-down, and check-in exports are the record as
# it stands. None imports back: each is a workflow outcome with its
# own gates (independence, quorum, evidence, lead authority), not a
# row copy.
DEBRIEF_FIELDS: tuple[str, ...] = field_tuple(
    "code incident_code facilitator_code scheduled_at status summary "
    "held_at closed_at lesson_count action_count open_action_count"
)

ACTION_FIELDS: tuple[str, ...] = field_tuple(
    "code debrief_code incident_code title owner_code due_on priority status completed_on evidence"
)

STANDDOWN_FIELDS: tuple[str, ...] = field_tuple(
    "code member_code ordered_by_code starts_on ends_on reason status "
    "cleared_by_code cleared_on notes"
)

CHECKIN_FIELDS: tuple[str, ...] = field_tuple(
    "member_code on_date sleep_minutes fatigue soreness illness notes"
)

REPAIR_FIELDS: tuple[str, ...] = field_tuple(
    "code segment_code zone_code title assigned_member_code priority "
    "opened_on due_on status completed_on notes"
)

LESSON_FIELDS: tuple[str, ...] = field_tuple(
    "id debrief_code incident_code incident_severity category severity "
    "text recorded_by_code created_at"
)

EXPOSURE_FIELDS: tuple[str, ...] = field_tuple(
    "id member_code zone_code kind started_at ended_at minutes altitude_m temperature_c_x10 notes"
)

ERROR_FIELDS: tuple[str, ...] = field_tuple("id at code exit_code command actor message")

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
