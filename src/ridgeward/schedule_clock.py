"""Weekday and wall-clock parsing for scheduling inputs.

Split from ``scheduling``, which keeps the coverage
requirement register. Weekday lists canonicalise to
Monday-first codes with duplicates refused, and clock
times are strict HH:MM: seconds and 24:00 never parse,
so a stored window always means what it reads as.
"""

from __future__ import annotations

from datetime import time

from ridgeward import vocab
from ridgeward.errors import ValidationError

_WEEKDAY_ALIASES = {
    "monday": "mon",
    "tuesday": "tue",
    "wednesday": "wed",
    "thursday": "thu",
    "friday": "fri",
    "saturday": "sat",
    "sunday": "sun",
}


def parse_weekdays(raw: str) -> tuple[str, ...]:
    """Canonical weekday codes in Monday-first order, duplicates refused."""
    parts = [part.strip().lower() for part in raw.split(",") if part.strip()]
    if not parts:
        raise ValidationError("weekdays must name at least one day", code="invalid_weekday")
    resolved: list[str] = []
    for part in parts:
        code = _WEEKDAY_ALIASES.get(part, part)
        if code not in vocab.WEEKDAY_CODES:
            raise ValidationError(
                f"weekday must be one of {', '.join(vocab.WEEKDAY_CODES)}, got {part!r}",
                code="invalid_weekday",
            )
        if code in resolved:
            raise ValidationError(f"weekday {code} is listed twice", code="invalid_weekday")
        resolved.append(code)
    return tuple(day for day in vocab.WEEKDAY_CODES if day in resolved)


def parse_clock(raw: str, field: str) -> time:
    """A strict HH:MM wall-clock time; seconds and 24:00 are refused."""
    text = raw.strip()
    pieces = text.split(":")
    if len(pieces) != 2 or len(pieces[0]) != 2 or len(pieces[1]) != 2:
        raise ValidationError(f"{field} must be HH:MM, got {raw!r}", code="invalid_time")
    if not (pieces[0].isdigit() and pieces[1].isdigit()):
        raise ValidationError(f"{field} must be HH:MM, got {raw!r}", code="invalid_time")
    hour, minute = int(pieces[0]), int(pieces[1])
    if hour > 23 or minute > 59:
        raise ValidationError(f"{field} must be HH:MM, got {raw!r}", code="invalid_time")
    return time(hour, minute)


def format_clock(value: time) -> str:
    return f"{value.hour:02d}:{value.minute:02d}"


def window_minutes(start: time, end: time) -> int:
    return (end.hour * 60 + end.minute) - (start.hour * 60 + start.minute)
