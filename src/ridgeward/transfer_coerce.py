"""Typed field extraction from untyped import rows.

Split from ``transfer_fields``: reading one field with its
type checked -- text, integer, boolean, weekday and set
lists -- lives here, while the importer specification DSL
and earned-status gates stay there. A wrong type fails
loudly with a stable code instead of being coerced.
"""

from __future__ import annotations

from typing import NoReturn

from ridgeward.errors import ValidationError


def _refuse_type(field: str, kind: str, value: object) -> NoReturn:
    raise ValidationError(f"{field} must be {kind}, got {value!r}", code="invalid_type")


def _text_field(record: dict[str, object], field: str, default: str = "") -> str:
    value = record.get(field, default)
    if value is None:
        return default
    if not isinstance(value, str):
        _refuse_type(field, "text", value)
    return value

def _optional_text_field(record: dict[str, object], field: str) -> str | None:
    value = record.get(field)
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        _refuse_type(field, "text", value)
    return value

def _optional_int_field(record: dict[str, object], field: str) -> int | None:
    value = record.get(field)
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        _refuse_type(field, "an integer", value)
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            raise ValidationError(
                f"{field} must be an integer, got {value!r}", code="invalid_int"
            ) from None
    _refuse_type(field, "an integer", value)

def _required_int_field(record: dict[str, object], field: str) -> int:
    value = _optional_int_field(record, field)
    if value is None:
        raise ValidationError(f"{field} is required", code="missing_field")
    return value

def _weekdays_field(record: dict[str, object]) -> str | None:
    """Weekdays as the export comma list, or a JSON list of day codes."""
    value = record.get("weekdays")
    if value is None or value == "":
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(isinstance(day, str) for day in value):
        return ",".join(value) or None
    _refuse_type("weekdays", "text or a list of day codes", value)

def _bool_field(record: dict[str, object], field: str, default: bool = False) -> bool:
    value = record.get(field, default)
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("true", "false", "1", "0", ""):
        return value.strip().lower() in ("true", "1")
    _refuse_type(field, "a boolean", value)

def _set_field(record: dict[str, object], field: str) -> tuple[str, ...]:
    """A vocabulary set as the export comma list, or a JSON list."""
    value = record.get(field)
    if value is None or value == "":
        return ()
    if isinstance(value, str):
        return tuple(part.strip() for part in value.split(",") if part.strip())
    if isinstance(value, list) and all(isinstance(part, str) for part in value):
        return tuple(value)
    _refuse_type(field, "text or a list of codes", value)
