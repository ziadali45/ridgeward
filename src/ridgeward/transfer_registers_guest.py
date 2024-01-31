"""Guest and commerce register importer declarations.

Venues, menu items, lost items, groups, parking, retail, tours,
kids, and spa registers, split from ``transfer_registers`` which
keeps the mountain and people registers. The earned-status rule
is the same: a venue or shop open without stock behind it, a
retail product discontinued, a tour product retired, and a kids
or spa room open are earned states import must not fabricate.
"""

from __future__ import annotations

from ridgeward import (
    dining_venues,
    guest_groups,
    guest_lost,
    kids_programmes,
    kids_rooms,
    parking_lots,
    parking_shuttle,
    retail_products,
    retail_shops,
    spa_rooms,
    spa_therapists,
    spa_treatments,
    tour_products,
)
from ridgeward import export_fields as ef
from ridgeward.transfer_fields import (
    _earned_gate,
    _Importer,
    _register_importer,
    _zero_gate,
    gated_importer,
)
from ridgeward.transfer_workflow import _create_menu_item

GUEST_IMPORTERS: dict[str, _Importer] = {
    "venues": gated_importer(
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
    "lostitems": gated_importer(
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
    "groups": gated_importer(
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
    "shops": gated_importer(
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
    "tourproducts": gated_importer(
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
    "kidsrooms": gated_importer(
        ef.KIDS_ROOM_FIELDS,
        "kids room record",
        kids_rooms.create_room,
        "code zone_code name age_band capacity! notes",
        "kids room",
        ("closed",),
        "kids_room_status_not_importable",
        "closed kids rooms",
    ),
    "kidsprogrammes": gated_importer(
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
    "sparooms": gated_importer(
        ef.SPA_ROOM_FIELDS,
        "spa room record",
        spa_rooms.create_room,
        "code name zone kind capacity! notes",
        "spa room",
        ("closed",),
        "spa_room_status_not_importable",
        "closed spa rooms",
    ),
    "spatreatments": gated_importer(
        ef.SPA_TREATMENT_FIELDS,
        "spa treatment record",
        spa_treatments.create_treatment,
        "code duration_minutes! price_cents! kind name qualification contraindications* notes",
        "spa treatment",
        ("active",),
        "spa_treatment_status_not_importable",
        "active spa treatments",
    ),
    "spatherapists": gated_importer(
        ef.SPA_THERAPIST_FIELDS,
        "spa therapist record",
        spa_therapists.create_therapist,
        "code member_code qualifications* turnaround_minutes~15 notes",
        "spa therapist",
        ("active",),
        "spa_therapist_status_not_importable",
        "active spa therapists",
    ),
}
