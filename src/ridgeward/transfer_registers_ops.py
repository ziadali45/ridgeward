"""Operations register importer declarations.

Split from ``transfer_registers``: facilities, contractors,
dogs, lifts, instructors, lesson products, rental items,
ticket products, gates, events, and fleet service/licence
importers, with earned-status gates wherever a status is
earned through a workflow.
"""

from __future__ import annotations

from ridgeward import (
    event_register,
    facilities,
    facility_contractors,
    fleet_ops,
    fleet_service,
    k9_dogs,
    lift_register,
    school_instructors,
    school_products,
    school_rentals,
    ticket_gates,
    ticket_products,
)
from ridgeward import export_fields as ef
from ridgeward.transfer_fields import _Importer, _register_importer, gated_importer

OPS_IMPORTERS: dict[str, _Importer] = {
    "facilities": gated_importer(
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
    "dogs": gated_importer(
        ef.DOG_FIELDS,
        "dog record",
        k9_dogs.create_dog,
        "code name breed born_on sex handler_code status=training notes",
        "dog",
        ("training", "rest"),
        "dog_status_not_importable",
        "training or resting dogs",
    ),
    "lifts": gated_importer(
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
    "instructors": gated_importer(
        ef.INSTRUCTOR_FIELDS,
        "instructor record",
        school_instructors.create_instructor,
        "code member_code cert_level languages disciplines notes",
        "instructor",
        ("active",),
        "instructor_status_not_importable",
        "active instructors",
    ),
    "lessonproducts": gated_importer(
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
    "rentalitems": gated_importer(
        ef.RENTAL_ITEM_FIELDS,
        "rental item record",
        school_rentals.create_item,
        "code kind size daily_rate_cents! notes",
        "rental item",
        ("available",),
        "rental_item_status_not_importable",
        "available rental items",
    ),
    "ticketproducts": gated_importer(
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
    "events": gated_importer(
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
    "fleetservices": gated_importer(
        ef.FLEET_SERVICE_FIELDS,
        "fleet service schedule record",
        fleet_service.create_schedule,
        "code vehicle_code kind interval_hours~ interval_km~ last_hours~ last_km~ last_on? notes",
        "fleet service schedule",
        ("active",),
        "fleet_service_status_not_importable",
        "active fleet service schedules",
    ),
    "fleetlicences": gated_importer(
        ef.FLEET_LICENCE_FIELDS,
        "fleet licence record",
        fleet_ops.create_licence,
        "code member_code vehicle_kind licence_number issued_on expires_on notes",
        "fleet licence",
        ("active",),
        "fleet_licence_status_not_importable",
        "active fleet licences",
    ),
}
