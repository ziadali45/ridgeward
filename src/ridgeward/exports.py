"""Record exports as JSON or CSV, one kind at a time.

Field sets live in ``export_fields`` and double as the import
contract: an exported file can be edited and imported back, so
both sides read the same tuples there.
"""

from __future__ import annotations

import csv
import io
import json
import os
import sqlite3
from collections.abc import Callable
from pathlib import Path

from ridgeward import (
    assets,
    banquet_coordinators,
    banquet_packages,
    banquet_spaces,
    billing,
    debrief_actions,
    debrief_lessons,
    debriefs,
    dining_menus,
    dining_venues,
    equipment,
    error_journal,
    event_register,
    exposure,
    facilities,
    facility_contractors,
    fleet,
    fleet_ops,
    fleet_service,
    forecast,
    guest_groups,
    guest_lost,
    k9_deployments,
    k9_dogs,
    kids_programmes,
    kids_rooms,
    lift_register,
    lodge_catalog,
    lodge_rooms,
    loyalty_campaigns,
    loyalty_members,
    loyalty_rewards,
    loyalty_tiers,
    materials,
    members,
    parking_lots,
    parking_shuttle,
    patients,
    permits,
    retail_products,
    retail_shops,
    safety,
    scheduling,
    school_instructors,
    school_products,
    school_rentals,
    snow_guns,
    snow_runs,
    snow_sources,
    spa_rooms,
    spa_therapists,
    spa_treatments,
    standdowns,
    teams,
    telemetry,
    terrain_boundary,
    terrain_features,
    terrain_repairs,
    ticket_gates,
    ticket_products,
    tour_products,
    training,
    volunteers,
    weather_alerts,
    wellness,
    work_orders,
    zones,
)
from ridgeward.errors import ValidationError
from ridgeward.export_fields import (
    ACTION_FIELDS,
    ASSET_FIELDS,
    BANQUET_COORDINATOR_FIELDS,
    BANQUET_PACKAGE_FIELDS,
    BANQUET_SPACE_FIELDS,
    BULLETIN_FIELDS,
    CHECKIN_FIELDS,
    CONTRACTOR_FIELDS,
    COURSE_FIELDS,
    DEBRIEF_FIELDS,
    DEPLOYMENT_FIELDS,
    DOG_FIELDS,
    ERROR_FIELDS,
    EVENT_FIELDS,
    EXPOSURE_FIELDS,
    FACILITY_FIELDS,
    FEATURE_FIELDS,
    FLEET_LICENCE_FIELDS,
    FLEET_SERVICE_FIELDS,
    GATE_FIELDS,
    GROUP_FIELDS,
    INSTRUCTOR_FIELDS,
    KIDS_PROGRAMME_FIELDS,
    KIDS_ROOM_FIELDS,
    LESSON_FIELDS,
    LESSON_PRODUCT_FIELDS,
    LIFT_FIELDS,
    LODGE_PROPERTY_FIELDS,
    LODGE_ROOM_FIELDS,
    LODGE_ROOM_TYPE_FIELDS,
    LODGE_SEASON_FIELDS,
    LOST_ITEM_FIELDS,
    LOT_FIELDS,
    LOYALTY_CAMPAIGN_FIELDS,
    LOYALTY_MEMBER_FIELDS,
    LOYALTY_REWARD_FIELDS,
    LOYALTY_TIER_FIELDS,
    MEMBER_FIELDS,
    MENU_ITEM_FIELDS,
    RENTAL_ITEM_FIELDS,
    REPAIR_FIELDS,
    REQUIREMENT_FIELDS,
    RETAIL_PRODUCT_FIELDS,
    ROUTE_FIELDS,
    SEGMENT_FIELDS,
    SHOP_FIELDS,
    SNOWGUN_FIELDS,
    SNOWRUN_FIELDS,
    SNOWSOURCE_FIELDS,
    SPA_ROOM_FIELDS,
    SPA_THERAPIST_FIELDS,
    SPA_TREATMENT_FIELDS,
    STANDDOWN_FIELDS,
    STATION_FIELDS,
    TEAM_FIELDS,
    TICKET_PRODUCT_FIELDS,
    TOUR_PRODUCT_FIELDS,
    VEHICLE_FIELDS,
    VENUE_FIELDS,
    VOLUNTEER_FIELDS,
    WORKORDER_FIELDS,
    ZONE_FIELDS,
)

EXPORT_KINDS = (
    "members",
    "zones",
    "equipment",
    "certifications",
    "teams",
    "patients",
    "courses",
    "materials",
    "stations",
    "vehicles",
    "volunteers",
    "signs",
    "invoices",
    "alerts",
    "permits",
    "bulletins",
    "requirements",
    "assets",
    "segments",
    "features",
    "debriefs",
    "actions",
    "standdowns",
    "checkins",
    "repairs",
    "lessons",
    "exposure",
    "errors",
    "snowguns",
    "snowsources",
    "snowruns",
    "facilities",
    "workorders",
    "contractors",
    "dogs",
    "deployments",
    "lifts",
    "instructors",
    "lessonproducts",
    "rentalitems",
    "ticketproducts",
    "gates",
    "events",
    "venues",
    "menuitems",
    "lostitems",
    "groups",
    "lots",
    "routes",
    "shops",
    "retailproducts",
    "tourproducts",
    "kidsrooms",
    "kidsprogrammes",
    "sparooms",
    "spatreatments",
    "spatherapists",
    "fleetservices",
    "fleetlicences",
    "lodgeproperties",
    "lodgeroomtypes",
    "lodgerooms",
    "lodgeseasons",
    "banquetspaces",
    "banquetpackages",
    "banquetcoordinators",
    "loyaltytiers",
    "loyaltymembers",
    "loyaltyrewards",
    "loyaltycampaigns",
)

# Kinds that export as one list call projected onto a field tuple.
# Kinds with reshaping logic keep explicit branches below.
_ListRows = Callable[[sqlite3.Connection], list[dict[str, object]]]
_PROJECTED: dict[str, tuple[_ListRows, tuple[str, ...]]] = {
    "teams": (teams.list_teams, TEAM_FIELDS),
    "courses": (training.list_courses, COURSE_FIELDS),
    "stations": (telemetry.list_stations, STATION_FIELDS),
    "vehicles": (fleet.list_vehicles, VEHICLE_FIELDS),
    "volunteers": (volunteers.list_volunteers, VOLUNTEER_FIELDS),
    "bulletins": (forecast.list_bulletins, BULLETIN_FIELDS),
    "assets": (assets.list_assets, ASSET_FIELDS),
    "segments": (terrain_boundary.list_segments, SEGMENT_FIELDS),
    "features": (terrain_features.list_features, FEATURE_FIELDS),
    "debriefs": (debriefs.list_debriefs, DEBRIEF_FIELDS),
    "actions": (debrief_actions.list_actions, ACTION_FIELDS),
    "standdowns": (standdowns.list_standdowns, STANDDOWN_FIELDS),
    "repairs": (terrain_repairs.list_repairs, REPAIR_FIELDS),
    "lessons": (debrief_lessons.list_lessons, LESSON_FIELDS),
    "exposure": (exposure.list_exposure, EXPOSURE_FIELDS),
    "snowguns": (snow_guns.list_guns, SNOWGUN_FIELDS),
    "snowsources": (snow_sources.list_sources, SNOWSOURCE_FIELDS),
    "snowruns": (snow_runs.list_runs, SNOWRUN_FIELDS),
    "facilities": (facilities.list_facilities, FACILITY_FIELDS),
    "workorders": (work_orders.list_work_orders, WORKORDER_FIELDS),
    "contractors": (facility_contractors.list_contractors, CONTRACTOR_FIELDS),
    "dogs": (k9_dogs.list_dogs, DOG_FIELDS),
    "deployments": (k9_deployments.list_deployments, DEPLOYMENT_FIELDS),
    "lifts": (lift_register.list_lifts, LIFT_FIELDS),
    "instructors": (school_instructors.list_instructors, INSTRUCTOR_FIELDS),
    "lessonproducts": (school_products.list_products, LESSON_PRODUCT_FIELDS),
    "rentalitems": (school_rentals.list_items, RENTAL_ITEM_FIELDS),
    "ticketproducts": (ticket_products.list_products, TICKET_PRODUCT_FIELDS),
    "gates": (ticket_gates.list_gates, GATE_FIELDS),
    "events": (event_register.list_events, EVENT_FIELDS),
    "venues": (dining_venues.list_venues, VENUE_FIELDS),
    "lostitems": (guest_lost.list_lost_items, LOST_ITEM_FIELDS),
    "groups": (guest_groups.list_groups, GROUP_FIELDS),
    "lots": (parking_lots.list_lots, LOT_FIELDS),
    "routes": (parking_shuttle.list_routes, ROUTE_FIELDS),
    "shops": (retail_shops.list_shops, SHOP_FIELDS),
    "retailproducts": (retail_products.list_products, RETAIL_PRODUCT_FIELDS),
    "tourproducts": (tour_products.list_products, TOUR_PRODUCT_FIELDS),
    "requirements": (scheduling.list_requirements, REQUIREMENT_FIELDS),
    "menuitems": (dining_menus.list_items, MENU_ITEM_FIELDS),
    "kidsrooms": (kids_rooms.list_rooms, KIDS_ROOM_FIELDS),
    "kidsprogrammes": (kids_programmes.list_programmes, KIDS_PROGRAMME_FIELDS),
    "sparooms": (spa_rooms.list_rooms, SPA_ROOM_FIELDS),
    "spatreatments": (spa_treatments.list_treatments, SPA_TREATMENT_FIELDS),
    "spatherapists": (spa_therapists.list_therapists, SPA_THERAPIST_FIELDS),
    "fleetservices": (fleet_service.list_schedules, FLEET_SERVICE_FIELDS),
    "fleetlicences": (fleet_ops.list_licences, FLEET_LICENCE_FIELDS),
    "lodgeproperties": (lodge_catalog.list_properties, LODGE_PROPERTY_FIELDS),
    "lodgeroomtypes": (lodge_catalog.list_room_types, LODGE_ROOM_TYPE_FIELDS),
    "lodgerooms": (lodge_rooms.list_rooms, LODGE_ROOM_FIELDS),
    "lodgeseasons": (lodge_catalog.list_seasons, LODGE_SEASON_FIELDS),
    "banquetspaces": (banquet_spaces.list_spaces, BANQUET_SPACE_FIELDS),
    "banquetpackages": (banquet_packages.list_packages, BANQUET_PACKAGE_FIELDS),
    "banquetcoordinators": (banquet_coordinators.list_coordinators, BANQUET_COORDINATOR_FIELDS),
    "loyaltytiers": (loyalty_tiers.list_tiers, LOYALTY_TIER_FIELDS),
    "loyaltymembers": (loyalty_members.list_members, LOYALTY_MEMBER_FIELDS),
    "loyaltyrewards": (loyalty_rewards.list_rewards, LOYALTY_REWARD_FIELDS),
    "loyaltycampaigns": (loyalty_campaigns.list_campaigns, LOYALTY_CAMPAIGN_FIELDS),
}


def _project(row: dict[str, object], fields: tuple[str, ...]) -> dict[str, object]:
    """One register row on its export fields.

    Set fields (weekdays, allergens, contraindications,
    qualifications) travel as the comma lists the CLI accepts and
    the importer reads back, so they join here once for every
    kind instead of each kind reshaping its own sets.
    """
    record: dict[str, object] = {}
    for field in fields:
        value = row[field]
        record[field] = ",".join(value) if isinstance(value, list) else value
    return record


def export_records(conn: sqlite3.Connection, kind: str) -> list[dict[str, object]]:
    projected = _PROJECTED.get(kind)
    if projected is not None:
        list_rows, fields = projected
        return [_project(row, fields) for row in list_rows(conn)]
    if kind == "members":
        rows = members.list_members(conn, limit=100000)
        return [{field: row[field] for field in MEMBER_FIELDS} for row in rows]
    if kind == "zones":
        rows = zones.list_zones(conn, limit=100000)
        return [{field: row[field] for field in ZONE_FIELDS} for row in rows]
    if kind == "equipment":
        rows = equipment.list_equipment(conn, limit=100000)
        return [
            {
                "code": row["code"],
                "name": row["name"],
                "kind": row["kind"],
                "zone_code": row["zone_code"],
                "serial": row["serial"],
                "last_checked_on": row["last_checked_on"],
                "status": row["status"],
                "next_due_on": row["next_due_on"],
            }
            for row in rows
        ]
    if kind == "certifications":
        return members.list_certifications(conn)
    if kind == "patients":
        return patients.list_patients(conn)
    if kind == "materials":
        return materials.list_stock(conn)
    if kind == "signs":
        return safety.list_signs(conn)
    if kind == "invoices":
        return billing.list_invoices(conn)
    if kind == "permits":
        return permits.list_permits(conn)
    if kind == "alerts":
        return weather_alerts.list_alerts(conn)
    if kind == "errors":
        rows = error_journal.list_events(conn, limit=error_journal.MAX_LIMIT)
        return [{field: row[field] for field in ERROR_FIELDS} for row in rows]
    if kind == "checkins":
        rows = wellness.list_checkins(conn, from_on="1970-01-01")
        return [{field: row[field] for field in CHECKIN_FIELDS} for row in rows]
    raise ValidationError(
        f"kind must be one of {', '.join(EXPORT_KINDS)}, got {kind!r}", code="invalid_choice"
    )


def export_json(conn: sqlite3.Connection, kind: str) -> str:
    payload = {"kind": kind, "records": export_records(conn, kind)}
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def export_csv(conn: sqlite3.Connection, kind: str) -> str:
    records = export_records(conn, kind)
    if not records:
        raise ValidationError(
            f"no {kind} records to export; CSV needs at least one row for headers",
            code="empty_export",
        )
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(records[0].keys()))
    writer.writeheader()
    for record in records:
        writer.writerow({key: "" if value is None else value for key, value in record.items()})
    return buffer.getvalue()


def write_export(path: Path, text: str) -> None:
    """Write an export file owner-only, like the database and backups.

    Exports can carry patient and invoice records, so a new file is
    created 0600 and an existing file is tightened to 0600 before the
    contents land in it.
    """
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            fd = -1
            handle.write(text)
    finally:
        if fd >= 0:
            os.close(fd)
