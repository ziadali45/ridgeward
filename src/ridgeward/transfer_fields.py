"""Typed field extraction for import records.

Import payloads arrive as untyped JSON/CSV rows. Every importer reads
its fields through these helpers so a wrong type, a missing required
integer, or a malformed weekday list fails loudly with a stable code
instead of being coerced, clamped, or skipped.
"""

from __future__ import annotations

from ridgeward.errors import ValidationError


def _text_field(record: dict[str, object], field: str, default: str = "") -> str:
    value = record.get(field, default)
    if value is None:
        return default
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text, got {value!r}", code="invalid_type")
    return value


def _optional_text_field(record: dict[str, object], field: str) -> str | None:
    value = record.get(field)
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text, got {value!r}", code="invalid_type")
    return value


def _optional_int_field(record: dict[str, object], field: str) -> int | None:
    value = record.get(field)
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValidationError(f"{field} must be an integer, got {value!r}", code="invalid_type")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            raise ValidationError(
                f"{field} must be an integer, got {value!r}", code="invalid_int"
            ) from None
    raise ValidationError(f"{field} must be an integer, got {value!r}", code="invalid_type")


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
    raise ValidationError(
        f"weekdays must be text or a list of day codes, got {value!r}", code="invalid_type"
    )


def _bool_field(record: dict[str, object], field: str, default: bool = False) -> bool:
    value = record.get(field, default)
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("true", "false", "1", "0", ""):
        return value.strip().lower() in ("true", "1")
    raise ValidationError(f"{field} must be a boolean, got {value!r}", code="invalid_type")


def _set_field(record: dict[str, object], field: str) -> tuple[str, ...]:
    """A vocabulary set as the export comma list, or a JSON list."""
    value = record.get(field)
    if value is None or value == "":
        return ()
    if isinstance(value, str):
        return tuple(part.strip() for part in value.split(",") if part.strip())
    if isinstance(value, list) and all(isinstance(part, str) for part in value):
        return tuple(value)
    raise ValidationError(
        f"{field} must be text or a list of codes, got {value!r}", code="invalid_type"
    )
