"""Guest and commerce export field tuples.

The event, dining, guest, parking, retail, tour, kids, spa, fleet
workshop, lodge, banquet, and loyalty register tuples of the export
contract. The mountain and patrol register tuples stay in
``export_fields``, which re-exports these names so exporters and
importers keep reading one namespace. The earned-status reasoning
for each family sits with its tuple, as before.
"""

from __future__ import annotations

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
