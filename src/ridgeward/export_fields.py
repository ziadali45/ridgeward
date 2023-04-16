"""Export field tuples: the import contract, stated once.

Every export kind projects its register rows onto one of these
tuples, and the matching importer reads the same tuple as its
allowed-field list, so an exported file can be edited and imported
back without the two sides drifting. The earned-status reasoning
for each register family sits with its tuple; the rendering and
projection mechanics live in ``exports``.
"""

from __future__ import annotations

MEMBER_FIELDS = ("code", "name", "role", "status", "phone", "email", "joined_on", "notes")

ZONE_FIELDS = ("code", "name", "kind", "difficulty", "status", "elevation_m", "notes")

EQUIPMENT_FIELDS = ("code", "name", "kind", "zone_code", "serial", "last_checked_on")

TEAM_FIELDS = ("code", "name", "kind", "status", "zone_code", "notes")

COURSE_FIELDS = ("code", "title", "certification_kind", "duration_minutes", "provider")

_STATION_FIELDS_TEXT = "code name zone_code elevation_m status installed_on notes"
STATION_FIELDS: tuple[str, ...] = tuple(_STATION_FIELDS_TEXT.split())

_VEHICLE_FIELDS_TEXT = "code name kind status odometer_km engine_hours acquired_on notes"
VEHICLE_FIELDS: tuple[str, ...] = tuple(_VEHICLE_FIELDS_TEXT.split())

_VOLUNTEER_FIELDS_TEXT = (
    "code name email phone joined_on orientation_on waiver_on emergency_contact notes"
)
VOLUNTEER_FIELDS: tuple[str, ...] = tuple(_VOLUNTEER_FIELDS_TEXT.split())


# Bulletin exports are the public record as published: author and
# reviewer codes, the validity window, and the overall danger with its
# label. Ratings, problems, and evidence stay in the bulletin detail;
# a bulletin is never imported back, because publication is a reviewed
# act, not a row copy.
_BULLETIN_FIELDS_TEXT = (
    "code region_code author_code reviewer_code valid_from valid_until "
    "status headline summary no_problem_statement overall_danger "
    "danger_label supersedes_code superseded_by_code published_at notes"
)
BULLETIN_FIELDS: tuple[str, ...] = tuple(_BULLETIN_FIELDS_TEXT.split())

# Requirement weekdays export as the same comma list the CLI accepts,
# so a weekday requirement round-trips through import unchanged; a
# date-range requirement exports empty weekdays with its two dates.
_REQUIREMENT_FIELDS_TEXT = (
    "code zone_code role min_count weekdays starts_on ends_on start_time "
    "end_time priority status notes"
)
REQUIREMENT_FIELDS: tuple[str, ...] = tuple(_REQUIREMENT_FIELDS_TEXT.split())

# Asset exports carry the register inputs plus lifecycle status. Only
# in-service assets import back: quarantine, retirement, and disposal
# are audited transitions, and import refuses to fabricate them.
_ASSET_FIELDS_TEXT = (
    "code name kind manufacturer model serial_number acquired_on "
    "purchase_cost_cents salvage_cents useful_life_months "
    "depreciation_method warranty_months equipment_code zone_code status "
    "notes"
)
ASSET_FIELDS: tuple[str, ...] = tuple(_ASSET_FIELDS_TEXT.split())

# Terrain exports carry the register inputs plus earned status. Only
# an ok segment / open feature imports back: needs-repair, closed,
# maintenance, and retired are earned through checks, inspections,
# and closures, and import refuses to fabricate them.
_SEGMENT_FIELDS_TEXT = (
    "code zone_code name kind length_m status check_interval_days installed_on notes"
)
SEGMENT_FIELDS: tuple[str, ...] = tuple(_SEGMENT_FIELDS_TEXT.split())

_FEATURE_FIELDS_TEXT = "code zone_code name kind difficulty status built_on size_m notes"
FEATURE_FIELDS: tuple[str, ...] = tuple(_FEATURE_FIELDS_TEXT.split())

# Debrief, action, stand-down, and check-in exports are the record as
# it stands. None imports back: each is a workflow outcome with its
# own gates (independence, quorum, evidence, lead authority), not a
# row copy.
_DEBRIEF_FIELDS_TEXT = (
    "code incident_code facilitator_code scheduled_at status summary "
    "held_at closed_at lesson_count action_count open_action_count"
)
DEBRIEF_FIELDS: tuple[str, ...] = tuple(_DEBRIEF_FIELDS_TEXT.split())

_ACTION_FIELDS_TEXT = (
    "code debrief_code incident_code title owner_code due_on priority status completed_on evidence"
)
ACTION_FIELDS: tuple[str, ...] = tuple(_ACTION_FIELDS_TEXT.split())

_STANDDOWN_FIELDS_TEXT = (
    "code member_code ordered_by_code starts_on ends_on reason status "
    "cleared_by_code cleared_on notes"
)
STANDDOWN_FIELDS: tuple[str, ...] = tuple(_STANDDOWN_FIELDS_TEXT.split())

_CHECKIN_FIELDS_TEXT = "member_code on_date sleep_minutes fatigue soreness illness notes"
CHECKIN_FIELDS: tuple[str, ...] = tuple(_CHECKIN_FIELDS_TEXT.split())

_REPAIR_FIELDS_TEXT = (
    "code segment_code zone_code title assigned_member_code priority "
    "opened_on due_on status completed_on notes"
)
REPAIR_FIELDS: tuple[str, ...] = tuple(_REPAIR_FIELDS_TEXT.split())

_LESSON_FIELDS_TEXT = (
    "id debrief_code incident_code incident_severity category severity "
    "text recorded_by_code created_at"
)
LESSON_FIELDS: tuple[str, ...] = tuple(_LESSON_FIELDS_TEXT.split())

_EXPOSURE_FIELDS_TEXT = (
    "id member_code zone_code kind started_at ended_at minutes altitude_m temperature_c_x10 notes"
)
EXPOSURE_FIELDS: tuple[str, ...] = tuple(_EXPOSURE_FIELDS_TEXT.split())

_ERROR_FIELDS_TEXT = "id at code exit_code command actor message"
ERROR_FIELDS: tuple[str, ...] = tuple(_ERROR_FIELDS_TEXT.split())

# Snowmaking register exports carry the inputs plus earned status.
# Only a ready gun imports back: running is earned by a run, the
# maintenance hold by open critical service, and retirement is
# terminal. A source imports with its level as recorded. Runs are
# workflow outcomes and never import.
_SNOWGUN_FIELDS_TEXT = "code name zone_code kind status rated_flow_lpm installed_on notes"
SNOWGUN_FIELDS: tuple[str, ...] = tuple(_SNOWGUN_FIELDS_TEXT.split())

_SNOWSOURCE_FIELDS_TEXT = "code name capacity_litres level_litres refill_lpm low_level_pct notes"
SNOWSOURCE_FIELDS: tuple[str, ...] = tuple(_SNOWSOURCE_FIELDS_TEXT.split())

_SNOWRUN_FIELDS_TEXT = (
    "code gun_code zone_code source_code operator_code window_code status "
    "starts_at ends_at planned_water_litres wet_bulb_c_x10 water_litres "
    "energy_kwh_x10 snow_depth_cm notes"
)
SNOWRUN_FIELDS: tuple[str, ...] = tuple(_SNOWRUN_FIELDS_TEXT.split())

# Facility register exports likewise: only an open facility imports
# back, because restricted and closed can be safety holds with a
# recorded reason. Contractors import as registered. Work orders are
# workflow outcomes and never import.
_FACILITY_FIELDS_TEXT = "code name kind status capacity zone_code opened_on notes"
FACILITY_FIELDS: tuple[str, ...] = tuple(_FACILITY_FIELDS_TEXT.split())

_WORKORDER_FIELDS_TEXT = (
    "code facility_code title category priority status requested_by_code "
    "assigned_member_code contractor_code opened_on due_on "
    "estimated_cost_cents actual_cost_cents completed_on notes"
)
WORKORDER_FIELDS: tuple[str, ...] = tuple(_WORKORDER_FIELDS_TEXT.split())

_CONTRACTOR_FIELDS_TEXT = "code name trade email phone insurance_expires_on status notes"
CONTRACTOR_FIELDS: tuple[str, ...] = tuple(_CONTRACTOR_FIELDS_TEXT.split())

# Dog exports carry the register inputs plus earned status. Only a
# training or resting dog imports back: operational is gated on a
# valid avalanche-search certification and retirement is terminal.
# Deployments are incident workflow outcomes and never import.
_DOG_FIELDS_TEXT = "code name breed born_on sex status handler_code notes"
DOG_FIELDS: tuple[str, ...] = tuple(_DOG_FIELDS_TEXT.split())

_DEPLOYMENT_FIELDS_TEXT = (
    "code dog_code incident_code handler_code deployed_at returned_at "
    "outcome area_searched_m2 notes"
)
DEPLOYMENT_FIELDS: tuple[str, ...] = tuple(_DEPLOYMENT_FIELDS_TEXT.split())

# Lift, school, and ticketing register exports carry the register
# inputs plus status. Operating, maintenance, and closed lifts are
# earned through checks, inspections, defects, and the operating
# day; a rented item through a rental; retired lesson and ticket
# products and non-active instructors through their status commands.
# Import refuses to fabricate any of those: only a standby lift, an
# active instructor or product, and an available item import back.
# A gate has no earned state, so it imports open or closed as
# recorded.
_LIFT_FIELDS_TEXT = (
    "code zone_code name kind status capacity_per_hour length_m vertical_m "
    "carriers wind_limit_kmh installed_on notes"
)
LIFT_FIELDS: tuple[str, ...] = tuple(_LIFT_FIELDS_TEXT.split())

_INSTRUCTOR_FIELDS_TEXT = "code member_code cert_level languages disciplines status notes"
INSTRUCTOR_FIELDS: tuple[str, ...] = tuple(_INSTRUCTOR_FIELDS_TEXT.split())

_LESSON_PRODUCT_FIELDS_TEXT = (
    "code name kind discipline duration_minutes max_students price_cents "
    "cancel_fee_pct status notes"
)
LESSON_PRODUCT_FIELDS: tuple[str, ...] = tuple(_LESSON_PRODUCT_FIELDS_TEXT.split())

_RENTAL_ITEM_FIELDS_TEXT = "code kind size status daily_rate_cents notes"
RENTAL_ITEM_FIELDS: tuple[str, ...] = tuple(_RENTAL_ITEM_FIELDS_TEXT.split())

_TICKET_PRODUCT_FIELDS_TEXT = (
    "code name kind validity_days points price_cents age_band min_age max_age "
    "zone_code refund_cutoff_on status notes"
)
TICKET_PRODUCT_FIELDS: tuple[str, ...] = tuple(_TICKET_PRODUCT_FIELDS_TEXT.split())

_GATE_FIELDS_TEXT = "code zone_code name points_cost duplicate_window_minutes status notes"
GATE_FIELDS: tuple[str, ...] = tuple(_GATE_FIELDS_TEXT.split())

# Event, dining, and guest register exports carry the register inputs
# plus earned status. Only a draft event imports back: open needs a
# course and two distinct required officials, full is earned by
# capacity, and running/completed/cancelled are workflow outcomes.
# A venue imports closed or seasonal only, because open is earned by
# an available menu item; a menu item imports with its availability
# exactly as recorded, allergen and dietary sets as the comma lists
# the CLI accepts. A lost item imports stored (unclaimed) only:
# claimed, returned, and disposed are earned by a proof-matched
# claim and elapsed retention, and the distinguishing detail travels
# with the record because a claim is matched against it. A group
# imports booked only: confirmed is earned by the chaperone ratio.
_EVENT_FIELDS_TEXT = (
    "code name kind zone_code starts_at ends_at entry_fee_cents capacity status "
    "course_name course_length_m course_vertical_m protest_window_minutes notes"
)
EVENT_FIELDS: tuple[str, ...] = tuple(_EVENT_FIELDS_TEXT.split())

_VENUE_FIELDS_TEXT = "code name kind zone_code seats status notes"
VENUE_FIELDS: tuple[str, ...] = tuple(_VENUE_FIELDS_TEXT.split())

_MENU_ITEM_FIELDS_TEXT = (
    "code menu_code name category price_cents allergens dietary available prep_minutes notes"
)
MENU_ITEM_FIELDS: tuple[str, ...] = tuple(_MENU_ITEM_FIELDS_TEXT.split())

_LOST_ITEM_FIELDS_TEXT = (
    "code kind description distinguishing_detail zone_code found_at finder_name "
    "storage_location estimated_value_cents retention_days status notes"
)
LOST_ITEM_FIELDS: tuple[str, ...] = tuple(_LOST_ITEM_FIELDS_TEXT.split())

_GROUP_FIELDS_TEXT = (
    "code kind name contact_name visit_on duration_hours headcount chaperone_count "
    "lunch_per_person_cents equipment_per_person_cents status notes"
)
GROUP_FIELDS: tuple[str, ...] = tuple(_GROUP_FIELDS_TEXT.split())

# Parking, retail, and tour register exports carry the register
# inputs plus status, never the live work hanging off them: a lot
# exports without its occupancy, permits, or incidents, a route
# without stops, schedules, or runs, a shop without its shelf and
# till counts, and a tour product without departures, guests, or
# revenue. Import follows the earned-status rule: a shop imports
# closed or seasonal only, because open is earned by a stocked
# active product; a retail product imports active with zero stock
# only, because stock arrives through movements and receipts and
# discontinuation is a shelf decision; a tour product imports
# active only, because retirement is terminal. A lot and a route
# have no earned status -- every status is a register choice at
# creation -- so both import exactly as recorded, with no vehicle
# inside and no run behind them.
_LOT_FIELDS_TEXT = (
    "code name zone_code capacity ev_spaces accessible_spaces status "
    "hourly_cents overstay_cents_per_hour lost_ticket_fee_cents "
    "grace_minutes max_stay_minutes notes"
)
LOT_FIELDS: tuple[str, ...] = tuple(_LOT_FIELDS_TEXT.split())

_ROUTE_FIELDS_TEXT = "code name origin destination status notes"
ROUTE_FIELDS: tuple[str, ...] = tuple(_ROUTE_FIELDS_TEXT.split())

_SHOP_FIELDS_TEXT = "code name kind zone_code status notes"
SHOP_FIELDS: tuple[str, ...] = tuple(_SHOP_FIELDS_TEXT.split())

_RETAIL_PRODUCT_FIELDS_TEXT = (
    "code shop_code name category price_cents cost_cents tax_bps "
    "stock_units reorder_point status notes"
)
RETAIL_PRODUCT_FIELDS: tuple[str, ...] = tuple(_RETAIL_PRODUCT_FIELDS_TEXT.split())

_TOUR_PRODUCT_FIELDS_TEXT = (
    "code name kind duration_minutes capacity price_cents min_age ability_level status notes"
)
TOUR_PRODUCT_FIELDS: tuple[str, ...] = tuple(_TOUR_PRODUCT_FIELDS_TEXT.split())

# Kids club, spa, and fleet workshop register exports carry the
# register inputs plus status, never the live work hanging off
# them: a kids room without enrolments or present children, a spa
# room, treatment, or therapist without bookings, a service
# schedule without completions or derived due state, and a licence
# without assignments. Import follows the earned-status rule: a
# kids room imports closed only, because open is earned by
# ratio-satisfying carers present with a lead and maintenance
# needs its stated reason; a spa room imports closed only,
# because a pool opens on an in-range water check that day and
# maintenance and retirement need their reasons. Programmes,
# treatments, therapists, schedules, and licences import in their
# starting state only -- active -- because retirement, leave, and
# revocation are audited decisions import must not fabricate.
# Contraindication and qualification sets export as the comma
# lists the CLI accepts. Fleet vehicles already export and import
# as ``vehicles``; the workshop registers beside them are the
# service schedules and licences.
_KIDS_ROOM_FIELDS_TEXT = "code name zone_code age_band capacity status notes"
KIDS_ROOM_FIELDS: tuple[str, ...] = tuple(_KIDS_ROOM_FIELDS_TEXT.split())

_KIDS_PROGRAMME_FIELDS_TEXT = (
    "code name kind price_cents min_age_months max_age_months "
    "start_minute end_minute late_fee_cents status notes"
)
KIDS_PROGRAMME_FIELDS: tuple[str, ...] = tuple(_KIDS_PROGRAMME_FIELDS_TEXT.split())

_SPA_ROOM_FIELDS_TEXT = "code name zone kind capacity status notes"
SPA_ROOM_FIELDS: tuple[str, ...] = tuple(_SPA_ROOM_FIELDS_TEXT.split())

_SPA_TREATMENT_FIELDS_TEXT = (
    "code name kind duration_minutes price_cents qualification contraindications status notes"
)
SPA_TREATMENT_FIELDS: tuple[str, ...] = tuple(_SPA_TREATMENT_FIELDS_TEXT.split())

_SPA_THERAPIST_FIELDS_TEXT = "code member_code qualifications turnaround_minutes status notes"
SPA_THERAPIST_FIELDS: tuple[str, ...] = tuple(_SPA_THERAPIST_FIELDS_TEXT.split())

_FLEET_SERVICE_FIELDS_TEXT = (
    "code vehicle_code kind interval_hours interval_km last_hours last_km last_on status notes"
)
FLEET_SERVICE_FIELDS: tuple[str, ...] = tuple(_FLEET_SERVICE_FIELDS_TEXT.split())

_FLEET_LICENCE_FIELDS_TEXT = (
    "code member_code vehicle_kind licence_number issued_on expires_on status notes"
)
FLEET_LICENCE_FIELDS: tuple[str, ...] = tuple(_FLEET_LICENCE_FIELDS_TEXT.split())

# Lodge, banquet, and loyalty register exports carry the register
# inputs plus status, never the live work hanging off them: no
# reservations, housekeeping, bookings, milestones, points, earns,
# or redemptions travel. Import follows the earned-status rule. A
# lodge property imports open only and a room dirty only, because
# ready is earned by inspected cleaning, occupied by check-in, and
# closed, maintenance, out-of-service, and retired need their
# stated reasons; room types import active only. A banquet space
# imports closed only, because opening is deliberate and
# maintenance and retirement need reasons; packages and
# coordinators import active only. Loyalty tiers, members,
# rewards, and campaigns import active only, because suspension,
# closure, retirement, and cancellation are audited decisions --
# and a member's balance is earned points, never an import field.
# Feature, inclusion, specialty, and benefit sets export as the
# comma lists the CLI accepts. Rate seasons carry no status: the
# window and multiplier are the whole record.
_LODGE_PROPERTY_FIELDS_TEXT = "code name kind status notes"
LODGE_PROPERTY_FIELDS: tuple[str, ...] = tuple(_LODGE_PROPERTY_FIELDS_TEXT.split())

_LODGE_ROOM_TYPE_FIELDS_TEXT = (
    "code property_code name capacity base_rate_cents bed_kind status notes"
)
LODGE_ROOM_TYPE_FIELDS: tuple[str, ...] = tuple(_LODGE_ROOM_TYPE_FIELDS_TEXT.split())

_LODGE_ROOM_FIELDS_TEXT = "code property_code room_type_code floor features status notes"
LODGE_ROOM_FIELDS: tuple[str, ...] = tuple(_LODGE_ROOM_FIELDS_TEXT.split())

_LODGE_SEASON_FIELDS_TEXT = "code room_type_code name starts_on ends_on multiplier_bps notes"
LODGE_SEASON_FIELDS: tuple[str, ...] = tuple(_LODGE_SEASON_FIELDS_TEXT.split())

_BANQUET_SPACE_FIELDS_TEXT = (
    "code name kind seated_capacity standing_capacity theatre_capacity "
    "cabaret_capacity rental_cents status notes"
)
BANQUET_SPACE_FIELDS: tuple[str, ...] = tuple(_BANQUET_SPACE_FIELDS_TEXT.split())

_BANQUET_PACKAGE_FIELDS_TEXT = (
    "code name kind per_head_cents minimum_guests inclusions status notes"
)
BANQUET_PACKAGE_FIELDS: tuple[str, ...] = tuple(_BANQUET_PACKAGE_FIELDS_TEXT.split())

_BANQUET_COORDINATOR_FIELDS_TEXT = "code member_code specialties status notes"
BANQUET_COORDINATOR_FIELDS: tuple[str, ...] = tuple(_BANQUET_COORDINATOR_FIELDS_TEXT.split())

_LOYALTY_TIER_FIELDS_TEXT = "code name threshold_points earn_multiplier_bps benefits status notes"
LOYALTY_TIER_FIELDS: tuple[str, ...] = tuple(_LOYALTY_TIER_FIELDS_TEXT.split())

_LOYALTY_MEMBER_FIELDS_TEXT = "code name email pass_code enrolled_on status notes"
LOYALTY_MEMBER_FIELDS: tuple[str, ...] = tuple(_LOYALTY_MEMBER_FIELDS_TEXT.split())

_LOYALTY_REWARD_FIELDS_TEXT = "code name kind points_cost value_cents min_tier_code status notes"
LOYALTY_REWARD_FIELDS: tuple[str, ...] = tuple(_LOYALTY_REWARD_FIELDS_TEXT.split())

_LOYALTY_CAMPAIGN_FIELDS_TEXT = (
    "code name source_kind multiplier_bps starts_on ends_on status notes"
)
LOYALTY_CAMPAIGN_FIELDS: tuple[str, ...] = tuple(_LOYALTY_CAMPAIGN_FIELDS_TEXT.split())
