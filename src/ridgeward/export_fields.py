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
from ridgeward.export_fields_ops import CONTRACTOR_FIELDS as CONTRACTOR_FIELDS
from ridgeward.export_fields_ops import DEPLOYMENT_FIELDS as DEPLOYMENT_FIELDS
from ridgeward.export_fields_ops import DOG_FIELDS as DOG_FIELDS
from ridgeward.export_fields_ops import FACILITY_FIELDS as FACILITY_FIELDS
from ridgeward.export_fields_ops import GATE_FIELDS as GATE_FIELDS
from ridgeward.export_fields_ops import INSTRUCTOR_FIELDS as INSTRUCTOR_FIELDS
from ridgeward.export_fields_ops import LESSON_PRODUCT_FIELDS as LESSON_PRODUCT_FIELDS
from ridgeward.export_fields_ops import LIFT_FIELDS as LIFT_FIELDS
from ridgeward.export_fields_ops import RENTAL_ITEM_FIELDS as RENTAL_ITEM_FIELDS
from ridgeward.export_fields_ops import SNOWGUN_FIELDS as SNOWGUN_FIELDS
from ridgeward.export_fields_ops import SNOWRUN_FIELDS as SNOWRUN_FIELDS
from ridgeward.export_fields_ops import SNOWSOURCE_FIELDS as SNOWSOURCE_FIELDS
from ridgeward.export_fields_ops import TICKET_PRODUCT_FIELDS as TICKET_PRODUCT_FIELDS
from ridgeward.export_fields_ops import WORKORDER_FIELDS as WORKORDER_FIELDS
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
