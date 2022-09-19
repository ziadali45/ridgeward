"""Record exports as JSON or CSV, one kind at a time.

Export field sets double as the import contract: an exported file can
be edited and imported back, so both sides read the same tuples here.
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
    forecast,
    guest_groups,
    guest_lost,
    k9_deployments,
    k9_dogs,
    lift_register,
    materials,
    members,
    patients,
    permits,
    safety,
    scheduling,
    school_instructors,
    school_products,
    school_rentals,
    snow_guns,
    snow_runs,
    snow_sources,
    standdowns,
    teams,
    telemetry,
    terrain_boundary,
    terrain_features,
    terrain_repairs,
    ticket_gates,
    ticket_products,
    training,
    volunteers,
    weather_alerts,
    wellness,
    work_orders,
    zones,
)
from ridgeward.errors import ValidationError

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
)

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
}


def export_records(conn: sqlite3.Connection, kind: str) -> list[dict[str, object]]:
    projected = _PROJECTED.get(kind)
    if projected is not None:
        list_rows, fields = projected
        rows = list_rows(conn)
        return [{field: row[field] for field in fields} for row in rows]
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
    if kind == "requirements":
        exported: list[dict[str, object]] = []
        for row in scheduling.list_requirements(conn):
            record = {field: row[field] for field in REQUIREMENT_FIELDS}
            weekdays = row["weekdays"]
            record["weekdays"] = ",".join(weekdays) if isinstance(weekdays, list) else ""
            exported.append(record)
        return exported
    if kind == "menuitems":
        items: list[dict[str, object]] = []
        for row in dining_menus.list_items(conn):
            record = {field: row[field] for field in MENU_ITEM_FIELDS}
            for field in ("allergens", "dietary"):
                values = row[field]
                record[field] = ",".join(values) if isinstance(values, list) else ""
            items.append(record)
        return items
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
