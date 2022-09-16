"""JSON and CSV import with loud, per-row validation.

Imports run in one transaction with a savepoint per row: valid rows land,
invalid rows are reported with their position and reason, and the caller
gets a partial result (exit 1) rather than a silent skip or a lost batch.
Unknown fields are refused, never ignored. Register imports live
here; workflow imports (terrain, wellness, debrief) live in
``transfer_workflow`` and field extraction in ``transfer_fields``.
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Callable

from ridgeward import (
    assets,
    dining_menus,
    dining_venues,
    equipment,
    event_register,
    facilities,
    facility_contractors,
    fleet,
    guest_groups,
    guest_lost,
    k9_dogs,
    lift_register,
    members,
    scheduling,
    school_instructors,
    school_products,
    school_rentals,
    snow_guns,
    snow_sources,
    teams,
    telemetry,
    ticket_gates,
    ticket_products,
    training,
    transfer_fields,
    validation,
    vocab,
    volunteers,
    zones,
)
from ridgeward.errors import RidgewardError, ValidationError
from ridgeward.exports import (
    ASSET_FIELDS,
    CONTRACTOR_FIELDS,
    COURSE_FIELDS,
    DOG_FIELDS,
    EQUIPMENT_FIELDS,
    EVENT_FIELDS,
    FACILITY_FIELDS,
    GATE_FIELDS,
    GROUP_FIELDS,
    INSTRUCTOR_FIELDS,
    LESSON_PRODUCT_FIELDS,
    LIFT_FIELDS,
    LOST_ITEM_FIELDS,
    MEMBER_FIELDS,
    MENU_ITEM_FIELDS,
    RENTAL_ITEM_FIELDS,
    REQUIREMENT_FIELDS,
    SNOWGUN_FIELDS,
    SNOWSOURCE_FIELDS,
    STATION_FIELDS,
    TEAM_FIELDS,
    TICKET_PRODUCT_FIELDS,
    VEHICLE_FIELDS,
    VENUE_FIELDS,
    VOLUNTEER_FIELDS,
    ZONE_FIELDS,
)
from ridgeward.store import Store
from ridgeward.transfer_fields import (
    _optional_int_field,
    _optional_text_field,
    _required_int_field,
    _text_field,
    _weekdays_field,
)
from ridgeward.transfer_workflow import (
    _import_action,
    _import_checkin,
    _import_feature,
    _import_segment,
    _import_standdown,
)

IMPORT_KINDS = (
    "members",
    "zones",
    "equipment",
    "teams",
    "courses",
    "stations",
    "vehicles",
    "volunteers",
    "requirements",
    "assets",
    "segments",
    "features",
    "checkins",
    "standdowns",
    "actions",
    "snowguns",
    "snowsources",
    "facilities",
    "contractors",
    "dogs",
    # Alphabetical, unlike the export order: import choices read as
    # a lookup list, export choices group by area.
    "gates",
    "instructors",
    "lessonproducts",
    "lifts",
    "rentalitems",
    "ticketproducts",
    "events",
    "groups",
    "lostitems",
    "menuitems",
    "venues",
)


_Record = dict[str, object]
_Importer = Callable[[Store, str, _Record], _Record]
# A status gate: statuses that may import, the default when absent,
# and the refusal for earned statuses import must not fabricate.
_Gate = tuple[tuple[str, ...], str, str, Callable[[str], str]]


def _build_kwargs(spec: str, record: _Record) -> dict[str, object]:
    """Extract create-function arguments from a field specification.

    One token per field: ``name`` text, ``name?`` optional text,
    ``name!`` required integer, ``name~`` optional integer,
    ``name~12`` integer defaulting to 12,
    ``name=active`` text defaulting to ``active``, ``name*`` a
    comma-list set, ``name#true`` a boolean defaulting to true. The
    specification
    is the import contract for the kind, read against the export
    field tuple beside it in ``exports``.
    """
    kwargs: dict[str, object] = {}
    for token in spec.split():
        if token.endswith("?"):
            kwargs[token[:-1]] = _optional_text_field(record, token[:-1])
        elif token.endswith("!"):
            kwargs[token[:-1]] = _required_int_field(record, token[:-1])
        elif "~" in token:
            field, _, default = token.partition("~")
            value = _optional_int_field(record, field)
            if value is None and default:
                value = int(default)
            kwargs[field] = value
        elif token.endswith("*"):
            kwargs[token[:-1]] = transfer_fields._set_field(record, token[:-1])
        elif "#" in token:
            field, _, default = token.partition("#")
            kwargs[field] = transfer_fields._bool_field(record, field, default == "true")
        elif "=" in token:
            field, _, default = token.partition("=")
            kwargs[field] = _text_field(record, field, default) or default
        else:
            kwargs[token] = _text_field(record, token)
    return kwargs


def _register_importer(
    fields: tuple[str, ...],
    label: str,
    create: Callable[..., _Record],
    spec: str,
    gate: _Gate | None = None,
) -> _Importer:
    """One register importer from its declaration.

    Every register import is the same shape: refuse unknown fields,
    refuse earned statuses where a gate stands, extract typed fields
    per the specification, and hand them to the area's create
    function, which re-validates and audits.
    """

    def importer(store: Store, actor: str, record: _Record) -> _Record:
        validation.reject_unknown_fields(record, fields, label)
        if gate is not None:
            allowed, default, code, message = gate
            status = _text_field(record, "status", default) or default
            if status not in allowed:
                raise ValidationError(message(status), code=code)
        return create(store, actor, **_build_kwargs(spec, record))

    return importer


def _earned_gate(label: str, allowed: tuple[str, ...], code: str, allowed_text: str) -> _Gate:
    """Refuse every status outside ``allowed`` as fabrication.

    The first allowed status is the default when a hand-written
    record omits status altogether, matching the create function
    landing the register in exactly that state.
    """
    return (
        allowed,
        allowed[0],
        code,
        lambda status: (
            f"{label} status {status!r} cannot be imported; only "
            f"{allowed_text} import, and status changes go through "
            "their own commands"
        ),
    )


def _create_menu_item(
    store: Store,
    actor: str,
    *,
    code: str,
    menu_code: str,
    name: str,
    category: str,
    price_cents: int,
    allergens: tuple[str, ...] = (),
    dietary: tuple[str, ...] = (),
    available: bool = True,
    prep_minutes: int = 0,
    notes: str = "",
) -> _Record:
    """Menu items import with availability exactly as recorded.

    The register create spells the same fact from the other side
    (``unavailable``), so the importer adapter flips it once here
    rather than making the export field lie about its name.
    """
    return dining_menus.create_item(
        store,
        actor,
        menu_code=menu_code,
        code=code,
        name=name,
        category=category,
        price_cents=price_cents,
        allergens=allergens,
        dietary=dietary,
        prep_minutes=prep_minutes,
        unavailable=not available,
        notes=notes,
    )


def _import_requirement(store: Store, actor: str, record: _Record) -> _Record:
    validation.reject_unknown_fields(record, REQUIREMENT_FIELDS, "requirement record")
    status = validation.require_choice(
        _text_field(record, "status", "active") or "active",
        "status",
        vocab.REQUIREMENT_STATUSES,
    )
    min_count = _optional_int_field(record, "min_count")
    created = scheduling.create_requirement(
        store,
        actor,
        code=_text_field(record, "code"),
        zone_code=_text_field(record, "zone_code"),
        role=_text_field(record, "role"),
        min_count=1 if min_count is None else min_count,
        weekdays=_weekdays_field(record),
        starts_on=_optional_text_field(record, "starts_on"),
        ends_on=_optional_text_field(record, "ends_on"),
        start_time=_text_field(record, "start_time", "08:00") or "08:00",
        end_time=_text_field(record, "end_time", "16:00") or "16:00",
        priority=_text_field(record, "priority", "normal") or "normal",
        notes=_text_field(record, "notes"),
    )
    if status != "active":
        return scheduling.set_requirement_status(store, actor, str(created["code"]), status)
    return created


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
# earned state and imports available or 86'd as recorded.
_IMPORTERS: dict[str, _Importer] = {
    "members": _register_importer(
        MEMBER_FIELDS,
        "member record",
        members.create_member,
        "code name role status=active phone email joined_on? notes",
    ),
    "zones": _register_importer(
        ZONE_FIELDS,
        "zone record",
        zones.create_zone,
        "code name kind difficulty=unrated status=open elevation_m~ notes",
    ),
    "equipment": _register_importer(
        EQUIPMENT_FIELDS,
        "equipment record",
        equipment.create_equipment,
        "code name kind zone_code? serial last_checked_on?",
    ),
    "teams": _register_importer(
        TEAM_FIELDS,
        "team record",
        teams.create_team,
        "code name kind status=standby zone_code? notes",
    ),
    "courses": _register_importer(
        COURSE_FIELDS,
        "course record",
        training.create_course,
        "code title certification_kind duration_minutes! provider",
    ),
    "stations": _register_importer(
        STATION_FIELDS,
        "station record",
        telemetry.create_station,
        "code name zone_code? elevation_m~ status=active installed_on? notes",
    ),
    "vehicles": _register_importer(
        VEHICLE_FIELDS,
        "vehicle record",
        fleet.create_vehicle,
        "code name kind status=in_service odometer_km~0 engine_hours~0 acquired_on? notes",
    ),
    "volunteers": _register_importer(
        VOLUNTEER_FIELDS,
        "volunteer record",
        volunteers.create_volunteer,
        "code name email phone joined_on? orientation_on? waiver_on? emergency_contact notes",
    ),
    "requirements": _import_requirement,
    "assets": _register_importer(
        ASSET_FIELDS,
        "asset record",
        assets.create_asset,
        "code name kind? manufacturer model serial_number acquired_on "
        "purchase_cost_cents! salvage_cents~0 useful_life_months! "
        "depreciation_method=straight_line warranty_months~12 "
        "equipment_code? zone_code? notes",
        gate=_earned_gate(
            "asset", ("in_service",), "asset_status_not_importable", "in_service assets"
        ),
    ),
    "snowguns": _register_importer(
        SNOWGUN_FIELDS,
        "snow gun record",
        snow_guns.create_gun,
        "code name zone_code kind rated_flow_lpm! installed_on? notes",
        gate=_earned_gate("snow gun", ("ready",), "snowgun_status_not_importable", "ready guns"),
    ),
    "snowsources": _register_importer(
        SNOWSOURCE_FIELDS,
        "snow source record",
        snow_sources.create_source,
        "code name capacity_litres! level_litres! refill_lpm~0 low_level_pct~20 notes",
    ),
    "facilities": _register_importer(
        FACILITY_FIELDS,
        "facility record",
        facilities.create_facility,
        "code name kind zone_code? capacity~0 opened_on? notes",
        gate=_earned_gate(
            "facility", ("open",), "facility_status_not_importable", "open facilities"
        ),
    ),
    "contractors": _register_importer(
        CONTRACTOR_FIELDS,
        "contractor record",
        facility_contractors.create_contractor,
        "code name trade insurance_expires_on email phone status=active notes",
    ),
    "dogs": _register_importer(
        DOG_FIELDS,
        "dog record",
        k9_dogs.create_dog,
        "code name breed born_on sex handler_code status=training notes",
        gate=_earned_gate(
            "dog", ("training", "rest"), "dog_status_not_importable", "training or resting dogs"
        ),
    ),
    "lifts": _register_importer(
        LIFT_FIELDS,
        "lift record",
        lift_register.create_lift,
        "code zone_code name kind capacity_per_hour! length_m! vertical_m! "
        "carriers! wind_limit_kmh~60 installed_on? notes",
        gate=_earned_gate("lift", ("standby",), "lift_status_not_importable", "standby lifts"),
    ),
    "instructors": _register_importer(
        INSTRUCTOR_FIELDS,
        "instructor record",
        school_instructors.create_instructor,
        "code member_code cert_level languages disciplines notes",
        gate=_earned_gate(
            "instructor",
            ("active",),
            "instructor_status_not_importable",
            "active instructors",
        ),
    ),
    "lessonproducts": _register_importer(
        LESSON_PRODUCT_FIELDS,
        "lesson product record",
        school_products.create_product,
        "code name kind discipline duration_minutes! max_students! "
        "price_cents! cancel_fee_pct~50 notes",
        gate=_earned_gate(
            "lesson product",
            ("active",),
            "lesson_product_status_not_importable",
            "active lesson products",
        ),
    ),
    "rentalitems": _register_importer(
        RENTAL_ITEM_FIELDS,
        "rental item record",
        school_rentals.create_item,
        "code kind size daily_rate_cents! notes",
        gate=_earned_gate(
            "rental item",
            ("available",),
            "rental_item_status_not_importable",
            "available rental items",
        ),
    ),
    "ticketproducts": _register_importer(
        TICKET_PRODUCT_FIELDS,
        "ticket product record",
        ticket_products.create_product,
        "code name kind validity_days~ points~ price_cents! age_band=adult "
        "min_age~ max_age~ zone_code? refund_cutoff_on? notes",
        gate=_earned_gate(
            "ticket product",
            ("active",),
            "ticket_product_status_not_importable",
            "active ticket products",
        ),
    ),
    "gates": _register_importer(
        GATE_FIELDS,
        "gate record",
        ticket_gates.create_gate,
        "code zone_code name points_cost~1 duplicate_window_minutes~5 status=open notes",
    ),
    "events": _register_importer(
        EVENT_FIELDS,
        "event record",
        event_register.create_event,
        "code name kind zone_code starts_at ends_at entry_fee_cents! capacity! "
        "course_name? course_length_m~ course_vertical_m~ protest_window_minutes~30 notes",
        gate=_earned_gate("event", ("draft",), "event_status_not_importable", "draft events"),
    ),
    "venues": _register_importer(
        VENUE_FIELDS,
        "venue record",
        dining_venues.create_venue,
        "code name kind zone_code seats! status=closed notes",
        gate=_earned_gate(
            "venue",
            ("closed", "seasonal"),
            "venue_status_not_importable",
            "closed or seasonal venues",
        ),
    ),
    "menuitems": _register_importer(
        MENU_ITEM_FIELDS,
        "menu item record",
        _create_menu_item,
        "code menu_code name category price_cents! allergens* dietary* "
        "available#true prep_minutes~0 notes",
    ),
    "lostitems": _register_importer(
        LOST_ITEM_FIELDS,
        "lost item record",
        guest_lost.register_item,
        "code kind description distinguishing_detail zone_code found_at? finder_name "
        "storage_location estimated_value_cents~ retention_days~ notes",
        gate=_earned_gate(
            "lost item", ("stored",), "lost_item_status_not_importable", "stored lost items"
        ),
    ),
    "groups": _register_importer(
        GROUP_FIELDS,
        "group record",
        guest_groups.create_group,
        "code kind name contact_name visit_on duration_hours~4 headcount! "
        "chaperone_count~0 lunch_per_person_cents~0 equipment_per_person_cents~0 notes",
        gate=_earned_gate("group", ("booked",), "group_status_not_importable", "booked groups"),
    ),
    "segments": _import_segment,
    "features": _import_feature,
    "checkins": _import_checkin,
    "standdowns": _import_standdown,
    "actions": _import_action,
}


def parse_import_payload(text: str, kind: str, fmt: str) -> list[dict[str, object]]:
    if kind not in IMPORT_KINDS:
        raise ValidationError(
            f"kind must be one of {', '.join(IMPORT_KINDS)}, got {kind!r}", code="invalid_choice"
        )
    if fmt == "json":
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValidationError(
                f"import file is not valid JSON: {exc}", code="invalid_json"
            ) from None
        if isinstance(payload, dict):
            payload_kind = payload.get("kind")
            if payload_kind is not None and payload_kind != kind:
                raise ValidationError(
                    f"import file holds {payload_kind!r} records, not {kind!r}",
                    code="kind_mismatch",
                )
            records = payload.get("records")
        else:
            records = payload
        if not isinstance(records, list):
            raise ValidationError(
                "JSON import must be a list of records or an object with a 'records' list",
                code="invalid_import_shape",
            )
        parsed: list[dict[str, object]] = []
        for index, record in enumerate(records, start=1):
            if not isinstance(record, dict):
                raise ValidationError(
                    f"record {index} is not an object", code="invalid_import_shape"
                )
            parsed.append({str(key): value for key, value in record.items()})
        return parsed
    if fmt == "csv":
        reader = csv.DictReader(io.StringIO(text))
        if reader.fieldnames is None:
            raise ValidationError("CSV import has no header row", code="invalid_csv")
        rows: list[dict[str, object]] = []
        for row in reader:
            if None in row:
                raise ValidationError("CSV row has more values than the header", code="invalid_csv")
            rows.append({key: value for key, value in row.items() if key is not None})
        return rows
    raise ValidationError(f"format must be json or csv, got {fmt!r}", code="invalid_choice")


def import_records(
    store: Store, actor: str, kind: str, records: list[dict[str, object]]
) -> dict[str, object]:
    importer = _IMPORTERS.get(kind)
    if importer is None:
        raise ValidationError(
            f"kind must be one of {', '.join(IMPORT_KINDS)}, got {kind!r}", code="invalid_choice"
        )
    if not records:
        raise ValidationError("import contains no records", code="empty_import")
    imported: list[str] = []
    failures: list[dict[str, object]] = []
    with store.write_transaction():
        for index, record in enumerate(records, start=1):
            try:
                with store.savepoint(f"import_row_{index}"):
                    created = importer(store, actor, record)
            except RidgewardError as exc:
                failures.append({"row": index, "error": exc.code, "message": exc.message})
            else:
                imported.append(str(created["code"]))
    return {
        "kind": kind,
        "imported": imported,
        "imported_count": len(imported),
        "failed_count": len(failures),
        "failures": failures,
    }
