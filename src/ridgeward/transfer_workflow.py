"""Custom importers: workflow records and adapted registers.

These kinds differ from the declared register imports in
``transfer_registers``: each workflow row is an outcome with its
own gates, so only the state that can be created honestly imports
back (an ok segment, an open feature; the people workflows --
check-ins, stand-downs, actions -- live in
``transfer_workflow_people``), and the menu-item and
requirement registers need a
hand-written adapter or status step the declaration DSL cannot
state. Earned states refuse with a typed error rather than being
fabricated by the import.
"""

from __future__ import annotations

from ridgeward import dining_menu_items, scheduling, validation, vocab
from ridgeward import export_fields as ef
from ridgeward import terrain_boundary as _boundary
from ridgeward import terrain_feature_create as _features
from ridgeward.errors import ValidationError
from ridgeward.export_fields import (
    FEATURE_FIELDS,
    SEGMENT_FIELDS,
)
from ridgeward.store import Store
from ridgeward.transfer_coerce import (
    _optional_int_field,
    _optional_text_field,
    _required_int_field,
    _text_field,
    _weekdays_field,
)
from ridgeward.transfer_fields import _Record


def _terrain_common(record: dict[str, object]) -> dict[str, str]:
    """The code/zone/name/kind head every terrain register row shares."""
    return {
        "code": _text_field(record, "code"),
        "zone_code": _text_field(record, "zone_code"),
        "name": _text_field(record, "name"),
        "kind": _text_field(record, "kind"),
    }


def _import_segment(store: Store, actor: str, record: dict[str, object]) -> dict[str, object]:
    validation.reject_unknown_fields(record, SEGMENT_FIELDS, "segment record")
    status = _text_field(record, "status", "ok") or "ok"
    if status != "ok":
        raise ValidationError(
            f"segment status {status!r} cannot be imported; only ok segments "
            "import, and repair state is earned through boundary checks",
            code="segment_status_not_importable",
        )
    interval = _optional_int_field(record, "check_interval_days")
    return _boundary.create_segment(
        store,
        actor,
        **_terrain_common(record),
        length_m=_required_int_field(record, "length_m"),
        check_interval_days=7 if interval is None else interval,
        installed_on=_optional_text_field(record, "installed_on"),
        notes=_text_field(record, "notes"),
    )


def _import_feature(store: Store, actor: str, record: dict[str, object]) -> dict[str, object]:
    validation.reject_unknown_fields(record, FEATURE_FIELDS, "feature record")
    status = _text_field(record, "status", "open") or "open"
    if status != "open":
        raise ValidationError(
            f"feature status {status!r} cannot be imported; only open features "
            "import, and closure state is earned through inspections",
            code="feature_status_not_importable",
        )
    return _features.create_feature(
        store,
        actor,
        **_terrain_common(record),
        difficulty=_text_field(record, "difficulty", "medium") or "medium",
        size_m=_required_int_field(record, "size_m"),
        built_on=_optional_text_field(record, "built_on"),
        notes=_text_field(record, "notes"),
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
    return dining_menu_items.create_item(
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
    validation.reject_unknown_fields(record, ef.REQUIREMENT_FIELDS, "requirement record")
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
