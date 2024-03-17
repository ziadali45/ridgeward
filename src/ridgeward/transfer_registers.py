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

from ridgeward import (
    assets,
    equipment,
    fleet,
    members,
    snow_guns,
    snow_sources,
    teams,
    telemetry,
    training,
    volunteers,
    zones,
)
from ridgeward import export_fields as ef
from ridgeward.transfer_fields import (
    _Importer,
    _register_importer,
    gated_importer,
)
from ridgeward.transfer_registers_guest import GUEST_IMPORTERS
from ridgeward.transfer_registers_ops import OPS_IMPORTERS
from ridgeward.transfer_registers_round12 import ROUND12_IMPORTERS
from ridgeward.transfer_workflow import (
    _import_action,
    _import_checkin,
    _import_feature,
    _import_requirement,
    _import_segment,
    _import_standdown,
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
    "assets": gated_importer(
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
    "snowguns": gated_importer(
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
    "segments": _import_segment,
    "features": _import_feature,
    "checkins": _import_checkin,
    "standdowns": _import_standdown,
    "actions": _import_action,
}

_IMPORTERS.update(OPS_IMPORTERS)
_IMPORTERS.update(GUEST_IMPORTERS)
_IMPORTERS.update(ROUND12_IMPORTERS)
