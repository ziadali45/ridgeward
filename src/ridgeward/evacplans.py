"""Lift evacuation plans: one per lift, with chair and seat counts."""

from __future__ import annotations

from ridgeward import records, validation, vocab, zones
from ridgeward.declared_creates import creator
from ridgeward.errors import ValidationError
from ridgeward.register_lists import listing
from ridgeward.store import Store

_PLAN_SELECT = (
    "SELECT p.*, z.code AS zone_code FROM evacuation_plans p JOIN zones z ON z.id = p.zone_id "
)
_PLAN_FIELDS_TEXT = "id code zone_code name chair_count seats_per_chair status notes"
_PLAN_FIELDS: tuple[str, ...] = tuple(_PLAN_FIELDS_TEXT.split())


get_plan = records.code_getter(
    _PLAN_SELECT + "WHERE p.code = ?", _PLAN_FIELDS, "evacuation plan", "evac_plan_not_found"
)


def _plan_prepare(store: Store, cleaned: dict[str, object]) -> None:
    zone = zones.get_zone(store.conn, str(cleaned["zone_code"]))
    if zone["kind"] != "lift":
        raise ValidationError(
            f"zone {zone['code']} is a {zone['kind']}, not a lift; "
            "evacuation plans belong to lifts",
            code="zone_not_lift",
        )
    cleaned["zone_id"] = records.record_id(zone)
    cleaned["_zone_code"] = zone["code"]


create_plan = creator(
    "evacuation_plans",
    "evacuation_plan",
    "evacuation plan",
    "duplicate_evac_plan_code",
    get_plan,
    (
        ("code", validation.code_field("evacuation plan code")),
        ("name", validation.text("name", 120)),
        ("chair_count", validation.bounded("chair_count", 1000, 1)),
        ("seats_per_chair", validation.bounded("seats_per_chair", 12, 1), 4),
        ("notes", validation.optional("notes"), ""),
        ("zone_code", None),
    ),
    "code zone_id name chair_count seats_per_chair status notes",
    literals={"status": "active"},
    prepare=_plan_prepare,
    detail=lambda c: {"code": c["code"], "zone": c["_zone_code"], "chairs": c["chair_count"]},
)


list_plans = listing(
    _PLAN_SELECT,
    _PLAN_FIELDS,
    (("status", "p.status", vocab.EVAC_PLAN_STATUSES),),
    search_columns=(),
)
