"""Shared input validation helpers.

Every helper either returns a clean value or raises :class:`ValidationError`.
Nothing here clamps, truncates, or substitutes a default for bad input.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from ridgeward.errors import UnknownFieldError, ValidationError

CODE_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9_-]{1,31}$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _checked_length(text: str, field: str, max_length: int) -> str:
    """One length rule for required and optional text alike."""
    if len(text) > max_length:
        raise ValidationError(
            f"{field} must be at most {max_length} characters, got {len(text)}",
            code="field_too_long",
        )
    return text


def require_text(value: str | None, field: str, *, max_length: int = 200) -> str:
    if value is None:
        raise ValidationError(f"{field} is required", code="missing_field")
    text = value.strip()
    if not text:
        raise ValidationError(f"{field} must not be blank", code="blank_field")
    return _checked_length(text, field, max_length)


def optional_text(value: str | None, field: str, *, max_length: int = 500) -> str:
    if value is None:
        return ""
    return _checked_length(value.strip(), field, max_length)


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
            f"{field} must be one of {', '.join(allowed)}, got {value!r}", code="invalid_choice"
        )
    return text


def require_int(
    value: int | None, field: str, *, minimum: int | None = None, maximum: int | None = None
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
    value: int | None, field: str, *, minimum: int | None = None, maximum: int | None = None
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
        raise UnknownFieldError(f"{context} has unknown field(s): {', '.join(unknown)}")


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


# Cleaner factories for table-driven field collection: an update
# function states each field once -- name, raw value, and the
# cleaner its create path uses -- instead of repeating the
# ``if value is not None: updates[field] = clean(value)`` shape
# per field. The factories bind the field name and bounds the
# direct calls spelled out, so error codes and messages match.
Cleaner = Callable[[Any], object]


def choice(field: str, choices: Iterable[str]) -> Callable[[str], str]:
    """A cleaner requiring one of ``choices`` for ``field``."""
    return lambda value: require_choice(value, field, choices)


def code_field(label: str) -> Callable[[str], str]:
    """A cleaner requiring a register code for ``label``."""
    return lambda value: require_code(value, label)


def bounded(field: str, maximum: int, minimum: int = 0) -> Callable[[int], int]:
    """A cleaner requiring an integer inside ``[minimum, maximum]``."""
    return lambda value: require_int(value, field, minimum=minimum, maximum=maximum)


def bounded_cleaner(bounds: dict[str, tuple[int, int]], field: str) -> Cleaner:
    """The bounded cleaner for ``field`` in a module's bounds table.

    Create and update paths share the table, so the two can
    never disagree about a limit.
    """
    low, high = bounds[field]
    return bounded(field, high, low)


def optional_int_field(
    field: str, maximum: int, minimum: int = 0
) -> Callable[[int | None], int | None]:
    """A cleaner for an optional integer inside ``[minimum, maximum]``."""
    return lambda value: optional_int(value, field, minimum=minimum, maximum=maximum)


def text(field: str, max_length: int = 160) -> Callable[[str], str]:
    """A cleaner requiring trimmed text for ``field``."""
    return lambda value: require_text(value, field, max_length=max_length)


def optional(field: str, max_length: int = 500) -> Callable[[str], str]:
    """A cleaner for optional text: trimmed, length-checked, blank ok."""
    return lambda value: optional_text(value, field, max_length=max_length)


def collect_updates(*fields: tuple[str, object, Cleaner]) -> dict[str, object]:
    """Validated updates from ``(field, value, cleaner)`` rows.

    A ``None`` value means the caller did not pass the field, so
    the row is skipped and its cleaner never runs; every other
    value is cleaned exactly as the direct call would clean it.
    """
    return {name: clean(value) for name, value, clean in fields if value is not None}
