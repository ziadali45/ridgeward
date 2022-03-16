"""Shared input validation helpers.

Every helper either returns a clean value or raises :class:`ValidationError`.
Nothing here clamps, truncates, or substitutes a default for bad input.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

from ridgeward.errors import UnknownFieldError, ValidationError

CODE_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9_-]{1,31}$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def require_text(value: str | None, field: str, *, max_length: int = 200) -> str:
    if value is None:
        raise ValidationError(f"{field} is required", code="missing_field")
    text = value.strip()
    if not text:
        raise ValidationError(f"{field} must not be blank", code="blank_field")
    if len(text) > max_length:
        raise ValidationError(
            f"{field} must be at most {max_length} characters, got {len(text)}",
            code="field_too_long",
        )
    return text


def optional_text(value: str | None, field: str, *, max_length: int = 500) -> str:
    if value is None:
        return ""
    text = value.strip()
    if len(text) > max_length:
        raise ValidationError(
            f"{field} must be at most {max_length} characters, got {len(text)}",
            code="field_too_long",
        )
    return text


def require_code(value: str | None, field: str = "code") -> str:
    text = require_text(value, field, max_length=32).upper()
    if not CODE_PATTERN.match(text):
        raise ValidationError(
            f"{field} must be 2-32 characters of A-Z, 0-9, '-' or '_', got {value!r}",
            code="invalid_code",
        )
    return text


def require_choice(value: str | None, field: str, choices: Iterable[str]) -> str:
    allowed = tuple(choices)
    text = require_text(value, field, max_length=64).lower()
    if text not in allowed:
        raise ValidationError(
            f"{field} must be one of {', '.join(allowed)}, got {value!r}",
            code="invalid_choice",
        )
    return text


def require_int(
    value: int | None,
    field: str,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int:
    if value is None or isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field} must be an integer, got {value!r}", code="invalid_int")
    if minimum is not None and value < minimum:
        raise ValidationError(
            f"{field} must be at least {minimum}, got {value}", code="out_of_range"
        )
    if maximum is not None and value > maximum:
        raise ValidationError(
            f"{field} must be at most {maximum}, got {value}", code="out_of_range"
        )
    return value


def optional_int(
    value: int | None,
    field: str,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int | None:
    if value is None:
        return None
    return require_int(value, field, minimum=minimum, maximum=maximum)


def require_email(value: str | None, field: str = "email") -> str:
    text = optional_text(value, field, max_length=254)
    if text and not EMAIL_PATTERN.match(text):
        raise ValidationError(
            f"{field} is not a valid email address: {value!r}", code="invalid_email"
        )
    return text


def require_actor(value: str | None) -> str:
    """Every mutation is audited, so an actor is always required."""
    return require_text(value, "actor", max_length=120)


def reject_unknown_fields(data: Mapping[str, object], allowed: Iterable[str], context: str) -> None:
    allowed_set = set(allowed)
    unknown = sorted(set(data) - allowed_set)
    if unknown:
        raise UnknownFieldError(
            f"{context} has unknown field(s): {', '.join(unknown)}",
        )


def escape_like(value: str) -> str:
    """Escape LIKE wildcards so user text matches literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def optional_choice(value: str | None, field: str, choices: Iterable[str]) -> str | None:
    """Validate an optional filter value; absent stays absent (SQL NULL)."""
    if value is None or value == "":
        return None
    return require_choice(value, field, choices)


def search_pattern(search: str | None) -> str | None:
    """LIKE pattern for a free-text search filter, wildcards escaped."""
    if search is None or not search.strip():
        return None
    return f"%{escape_like(search.strip())}%"
