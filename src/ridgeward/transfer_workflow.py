"""Importers for workflow records: terrain, wellness, and debrief.

These kinds differ from the register imports in ``transfer``: each row
is a workflow outcome with its own gates, so only the state that can
be created honestly imports back (an ok segment, an open feature, an
active stand-down, an open action). Earned states refuse with a typed
error rather than being fabricated by the import.
"""

from __future__ import annotations

from ridgeward import debrief_actions as _actions
from ridgeward import standdowns as _standdowns
from ridgeward import terrain_boundary as _boundary
from ridgeward import terrain_features as _features
from ridgeward import validation
from ridgeward import wellness as _wellness
from ridgeward.errors import ValidationError
from ridgeward.export_fields import (
    ACTION_FIELDS,
    CHECKIN_FIELDS,
    FEATURE_FIELDS,
    SEGMENT_FIELDS,
    STANDDOWN_FIELDS,
)
from ridgeward.store import Store
from ridgeward.transfer_fields import (
    _bool_field,
    _optional_int_field,
    _optional_text_field,
    _required_int_field,
    _text_field,
)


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


def _import_checkin(store: Store, actor: str, record: dict[str, object]) -> dict[str, object]:
    validation.reject_unknown_fields(record, CHECKIN_FIELDS, "check-in record")
    created = _wellness.submit_checkin(
        store,
        actor,
        member_code=_text_field(record, "member_code"),
        on_date=_optional_text_field(record, "on_date"),
        sleep_minutes=_required_int_field(record, "sleep_minutes"),
        fatigue=_required_int_field(record, "fatigue"),
        soreness=_required_int_field(record, "soreness"),
        illness=_bool_field(record, "illness"),
        notes=_text_field(record, "notes"),
    )
    # Check-ins are keyed by member and date, not a human code; the
    # import report names the row the same way operators refer to it.
    created["code"] = f"{created['member_code']}@{created['on_date']}"
    return created


def _import_standdown(store: Store, actor: str, record: dict[str, object]) -> dict[str, object]:
    validation.reject_unknown_fields(record, STANDDOWN_FIELDS, "stand-down record")
    status = _text_field(record, "status", "active") or "active"
    if status != "active" or _optional_text_field(record, "cleared_by_code"):
        raise ValidationError(
            f"stand-down status {status!r} cannot be imported; only active orders "
            "import, and clearing is a lead decision with its own command",
            code="standdown_status_not_importable",
        )
    return _standdowns.create_standdown(
        store,
        actor,
        code=_text_field(record, "code"),
        member_code=_text_field(record, "member_code"),
        ordered_by_code=_text_field(record, "ordered_by_code"),
        starts_on=_text_field(record, "starts_on"),
        ends_on=_text_field(record, "ends_on"),
        reason=_text_field(record, "reason"),
        notes=_text_field(record, "notes"),
    )


def _import_action(store: Store, actor: str, record: dict[str, object]) -> dict[str, object]:
    validation.reject_unknown_fields(record, ACTION_FIELDS, "action record")
    status = _text_field(record, "status", "open") or "open"
    if status != "open" or _text_field(record, "evidence"):
        raise ValidationError(
            f"action status {status!r} cannot be imported; only open actions "
            "import, and completion evidence is recorded through advance",
            code="action_status_not_importable",
        )
    return _actions.create_action(
        store,
        actor,
        code=_text_field(record, "code"),
        debrief_code=_text_field(record, "debrief_code"),
        title=_text_field(record, "title"),
        owner_code=_text_field(record, "owner_code"),
        due_on=_text_field(record, "due_on"),
        priority=_text_field(record, "priority", "normal") or "normal",
    )
