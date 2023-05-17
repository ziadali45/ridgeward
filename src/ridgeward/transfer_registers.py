"""Register importer declarations: one row per importable register.

Each declaration states the export field tuple, the record label,
the area create function, and the field specification the DSL in
``transfer_fields`` reads, with an earned-status gate wherever a
status is earned through a workflow. Parsing, per-row savepoints,
and the partial-import result live in ``transfer``; workflow
importers (terrain, wellness, debrief) live in
``transfer_workflow``.
"""

from __future__ import annotations

from collections.abc import Callable

from ridgeward import (
    assets,
    dining_venues,
    equipment,
    event_register,
    facilities,
    facility_contractors,
    fleet,
    fleet_ops,
    fleet_service,
    guest_groups,
    guest_lost,
    k9_dogs,
    kids_programmes,
    kids_rooms,
    lift_register,
    members,
    parking_lots,
    parking_shuttle,
    retail_products,
    retail_shops,
    school_instructors,
    school_products,
    school_rentals,
    snow_guns,
    snow_sources,
    spa_rooms,
    spa_therapists,
    spa_treatments,
    teams,
    telemetry,
    ticket_gates,
    ticket_products,
    tour_products,
    training,
    volunteers,
    zones,
)
from ridgeward import export_fields as ef
from ridgeward.transfer_fields import (
    _earned_gate,
    _Importer,
    _Record,
    _register_importer,
    _zero_gate,
)
from ridgeward.transfer_registers_round12 import ROUND12_IMPORTERS
from ridgeward.transfer_workflow import (
    _create_menu_item,
    _import_action,
    _import_checkin,
    _import_feature,
    _import_requirement,
    _import_segment,
    _import_standdown,
)


def _gated(
    fields: tuple[str, ...],
    label: str,
    create: Callable[..., _Record],
    spec: str,
    gate_label: str,
    allowed: tuple[str, ...],
    code: str,
    allowed_text: str,
) -> _Importer:
    """A register importer behind its earned-status gate, stated once."""
    return _register_importer(
        fields, label, create, spec, gate=_earned_gate(gate_label, allowed, code, allowed_text)
    )


# Register import declarations. A gate stands wherever a status is
# earned through a workflow -- asset quarantine/retirement/disposal,
# a gun running or held in maintenance, a facility safety hold, a
# dog operational or retired, a lift operating, held in maintenance,
# closed, or retired, an instructor or product stood down or
# retired, a rental item out on a rental -- because import must not
# fabricate it. An instructor additionally lands only on an existing
# active member, which the create function itself enforces; a gate
# has no earned state and imports open or closed as recorded.
# Spec defaults match the create functions' own: snow-source low
# level 20, lift wind limit 60, lesson cancel fee 50, gate points
# cost 1 and duplicate window 5. Round 09 adds the same rule for an
# event past draft, a venue open without an available item, a lost
# item past stored, and a group past booked; a menu item has no
# earned state and imports available or 86'd as recorded. Round 10
# adds a shop open without a stocked shelf, a retail product
# discontinued or carrying stock no movement earned, and a tour
# product retired; a lot and a route import as recorded, with no
# occupancy, sales, or bookings behind them.
_IMPORTERS: dict[str, _Importer] = {
    "members": _register_importer(
        ef.MEMBER_FIELDS,
        "member record",
        members.create_member,
        "code name role status=active phone email joined_on? notes",
    ),
    "zones": _register_importer(
        ef.ZONE_FIELDS,
        "zone record",
        zones.create_zone,
        "code name kind difficulty=unrated status=open elevation_m~ notes",
    ),
    "equipment": _register_importer(
        ef.EQUIPMENT_FIELDS,
        "equipment record",
        equipment.create_equipment,
        "code name kind zone_code? serial last_checked_on?",
    ),
    "teams": _register_importer(
        ef.TEAM_FIELDS,
        "team record",
        teams.create_team,
        "code name kind status=standby zone_code? notes",
    ),
    "courses": _register_importer(
        ef.COURSE_FIELDS,
        "course record",
        training.create_course,
        "code title certification_kind duration_minutes! provider",
    ),
    "stations": _register_importer(
        ef.STATION_FIELDS,
        "station record",
        telemetry.create_station,
        "code name zone_code? elevation_m~ status=active installed_on? notes",
    ),
    "vehicles": _register_importer(
        ef.VEHICLE_FIELDS,
        "vehicle record",
        fleet.create_vehicle,
        "code name kind status=in_service odometer_km~0 engine_hours~0 acquired_on? notes",
    ),
    "volunteers": _register_importer(
        ef.VOLUNTEER_FIELDS,
        "volunteer record",
        volunteers.create_volunteer,
        "code name email phone joined_on? orientation_on? waiver_on? emergency_contact notes",
    ),
    "requirements": _import_requirement,
    "assets": _gated(
        ef.ASSET_FIELDS,
        "asset record",
        assets.create_asset,
        "code name kind? manufacturer model serial_number acquired_on "
        "purchase_cost_cents! salvage_cents~0 useful_life_months! "
        "depreciation_method=straight_line warranty_months~12 "
        "equipment_code? zone_code? notes",
        "asset",
        ("in_service",),
        "asset_status_not_importable",
        "in_service assets",
    ),
    "snowguns": _gated(
        ef.SNOWGUN_FIELDS,
        "snow gun record",
        snow_guns.create_gun,
        "code name zone_code kind rated_flow_lpm! installed_on? notes",
        "snow gun",
        ("ready",),
        "snowgun_status_not_importable",
        "ready guns",
    ),
    "snowsources": _register_importer(
        ef.SNOWSOURCE_FIELDS,
        "snow source record",
        snow_sources.create_source,
        "code name capacity_litres! level_litres! refill_lpm~0 low_level_pct~20 notes",
    ),
    "facilities": _gated(
        ef.FACILITY_FIELDS,
        "facility record",
        facilities.create_facility,
        "code name kind zone_code? capacity~0 opened_on? notes",
        "facility",
        ("open",),
        "facility_status_not_importable",
        "open facilities",
    ),
    "contractors": _register_importer(
        ef.CONTRACTOR_FIELDS,
        "contractor record",
        facility_contractors.create_contractor,
        "code name trade insurance_expires_on email phone status=active notes",
    ),
    "dogs": _gated(
        ef.DOG_FIELDS,
        "dog record",
        k9_dogs.create_dog,
        "code name breed born_on sex handler_code status=training notes",
        "dog",
        ("training", "rest"),
        "dog_status_not_importable",
        "training or resting dogs",
    ),
    "lifts": _gated(
        ef.LIFT_FIELDS,
        "lift record",
        lift_register.create_lift,
        "code zone_code name kind capacity_per_hour! length_m! vertical_m! "
        "carriers! wind_limit_kmh~60 installed_on? notes",
        "lift",
        ("standby",),
        "lift_status_not_importable",
        "standby lifts",
    ),
    "instructors": _gated(
        ef.INSTRUCTOR_FIELDS,
        "instructor record",
        school_instructors.create_instructor,
        "code member_code cert_level languages disciplines notes",
        "instructor",
        ("active",),
        "instructor_status_not_importable",
        "active instructors",
    ),
    "lessonproducts": _gated(
        ef.LESSON_PRODUCT_FIELDS,
        "lesson product record",
        school_products.create_product,
        "code name kind discipline duration_minutes! max_students! "
        "price_cents! cancel_fee_pct~50 notes",
        "lesson product",
        ("active",),
        "lesson_product_status_not_importable",
        "active lesson products",
    ),
    "rentalitems": _gated(
        ef.RENTAL_ITEM_FIELDS,
        "rental item record",
        school_rentals.create_item,
        "code kind size daily_rate_cents! notes",
        "rental item",
        ("available",),
        "rental_item_status_not_importable",
        "available rental items",
    ),
    "ticketproducts": _gated(
        ef.TICKET_PRODUCT_FIELDS,
        "ticket product record",
        ticket_products.create_product,
        "code name kind validity_days~ points~ price_cents! age_band=adult "
        "min_age~ max_age~ zone_code? refund_cutoff_on? notes",
        "ticket product",
        ("active",),
        "ticket_product_status_not_importable",
        "active ticket products",
    ),
    "gates": _register_importer(
        ef.GATE_FIELDS,
        "gate record",
        ticket_gates.create_gate,
        "code zone_code name points_cost~1 duplicate_window_minutes~5 status=open notes",
    ),
    "events": _gated(
        ef.EVENT_FIELDS,
        "event record",
        event_register.create_event,
        "code name kind zone_code starts_at ends_at entry_fee_cents! capacity! "
        "course_name? course_length_m~ course_vertical_m~ protest_window_minutes~30 notes",
        "event",
        ("draft",),
        "event_status_not_importable",
        "draft events",
    ),
    "venues": _gated(
        ef.VENUE_FIELDS,
        "venue record",
        dining_venues.create_venue,
        "code name kind zone_code seats! status=closed notes",
        "venue",
        ("closed", "seasonal"),
        "venue_status_not_importable",
        "closed or seasonal venues",
    ),
    "menuitems": _register_importer(
        ef.MENU_ITEM_FIELDS,
        "menu item record",
        _create_menu_item,
        "code menu_code name category price_cents! allergens* dietary* "
        "available#true prep_minutes~0 notes",
    ),
    "lostitems": _gated(
        ef.LOST_ITEM_FIELDS,
        "lost item record",
        guest_lost.register_item,
        "code kind description distinguishing_detail zone_code found_at? finder_name "
        "storage_location estimated_value_cents~ retention_days~ notes",
        "lost item",
        ("stored",),
        "lost_item_status_not_importable",
        "stored lost items",
    ),
    "groups": _gated(
        ef.GROUP_FIELDS,
        "group record",
        guest_groups.create_group,
        "code kind name contact_name visit_on duration_hours~4 headcount! "
        "chaperone_count~0 lunch_per_person_cents~0 equipment_per_person_cents~0 notes",
        "group",
        ("booked",),
        "group_status_not_importable",
        "booked groups",
    ),
    "lots": _register_importer(
        ef.LOT_FIELDS,
        "parking lot record",
        parking_lots.create_lot,
        "code name zone_code capacity! ev_spaces~0 accessible_spaces~0 "
        "status=open hourly_cents~0 overstay_cents_per_hour~0 "
        "lost_ticket_fee_cents~0 grace_minutes~0 max_stay_minutes~0 notes",
    ),
    "routes": _register_importer(
        ef.ROUTE_FIELDS,
        "shuttle route record",
        parking_shuttle.create_route,
        "code name origin destination status=active notes",
    ),
    "shops": _gated(
        ef.SHOP_FIELDS,
        "retail shop record",
        retail_shops.create_shop,
        "code name kind zone_code status=closed notes",
        "shop",
        ("closed", "seasonal"),
        "shop_status_not_importable",
        "closed or seasonal shops",
    ),
    "retailproducts": _register_importer(
        ef.RETAIL_PRODUCT_FIELDS,
        "retail product record",
        retail_products.create_product,
        "code shop_code name category price_cents! cost_cents~0 "
        "tax_bps~875 stock_units~0 reorder_point~0 notes",
        gate=_earned_gate(
            "retail product",
            ("active",),
            "retail_product_status_not_importable",
            "active retail products",
        ),
        refuse=_zero_gate(
            "stock_units",
            "retail product",
            "retail_product_stock_not_importable",
            "stock arrives through movements and receipts",
        ),
    ),
    "tourproducts": _gated(
        ef.TOUR_PRODUCT_FIELDS,
        "tour product record",
        tour_products.create_product,
        "code name kind duration_minutes! capacity! price_cents! "
        "min_age~0 ability_level=first_time notes",
        "tour product",
        ("active",),
        "tour_product_status_not_importable",
        "active tour products",
    ),
    "kidsrooms": _gated(
        ef.KIDS_ROOM_FIELDS,
        "kids room record",
        kids_rooms.create_room,
        "code zone_code name age_band capacity! notes",
        "kids room",
        ("closed",),
        "kids_room_status_not_importable",
        "closed kids rooms",
    ),
    "kidsprogrammes": _gated(
        ef.KIDS_PROGRAMME_FIELDS,
        "kids programme record",
        kids_programmes.create_programme,
        "code kind name price_cents! min_age_months! max_age_months! "
        "start_minute! end_minute! late_fee_cents~0 notes",
        "kids programme",
        ("active",),
        "kids_programme_status_not_importable",
        "active kids programmes",
    ),
    "sparooms": _gated(
        ef.SPA_ROOM_FIELDS,
        "spa room record",
        spa_rooms.create_room,
        "code name zone kind capacity! notes",
        "spa room",
        ("closed",),
        "spa_room_status_not_importable",
        "closed spa rooms",
    ),
    "spatreatments": _gated(
        ef.SPA_TREATMENT_FIELDS,
        "spa treatment record",
        spa_treatments.create_treatment,
        "code duration_minutes! price_cents! kind name qualification contraindications* notes",
        "spa treatment",
        ("active",),
        "spa_treatment_status_not_importable",
        "active spa treatments",
    ),
    "spatherapists": _gated(
        ef.SPA_THERAPIST_FIELDS,
        "spa therapist record",
        spa_therapists.create_therapist,
        "code member_code qualifications* turnaround_minutes~15 notes",
        "spa therapist",
        ("active",),
        "spa_therapist_status_not_importable",
        "active spa therapists",
    ),
    "fleetservices": _gated(
        ef.FLEET_SERVICE_FIELDS,
        "fleet service schedule record",
        fleet_service.create_schedule,
        "code vehicle_code kind interval_hours~ interval_km~ last_hours~ last_km~ last_on? notes",
        "fleet service schedule",
        ("active",),
        "fleet_service_status_not_importable",
        "active fleet service schedules",
    ),
    "fleetlicences": _gated(
        ef.FLEET_LICENCE_FIELDS,
        "fleet licence record",
        fleet_ops.create_licence,
        "code member_code vehicle_kind licence_number issued_on expires_on notes",
        "fleet licence",
        ("active",),
        "fleet_licence_status_not_importable",
        "active fleet licences",
    ),
    "segments": _import_segment,
    "features": _import_feature,
    "checkins": _import_checkin,
    "standdowns": _import_standdown,
    "actions": _import_action,
}

_IMPORTERS.update(ROUND12_IMPORTERS)
