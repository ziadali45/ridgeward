"""Shared arithmetic for the operations-analytics reports.

Every report under ``ops`` derives its rates the same way: exact
integer inputs, scaled by one hundred, rounded half up (away from
zero for signed variances), and ``None`` rather than a fabricated
zero when the denominator is empty. Windows and as-of days parse
through the same strict date rules as the rest of the tool, and a
backwards window is refused instead of silently returning nothing.
"""

from __future__ import annotations

from datetime import date

from ridgeward import timeutil, validation
from ridgeward.errors import ValidationError


def window(from_on: str | None, to_on: str | None) -> tuple[date | None, date | None]:
    """An optional inclusive date window, refused when backwards."""
    start = timeutil.parse_date(from_on, "from_on") if from_on else None
    end = timeutil.parse_date(to_on, "to_on") if to_on else None
    if start is not None and end is not None and end < start:
        raise ValidationError(
            f"to_on {end.isoformat()} precedes from_on {start.isoformat()}",
            code="invalid_interval",
        )
    return start, end


def as_of_day(as_of: str | None) -> date:
    """The report day: the stated date, or today in UTC."""
    return timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()


def bounded(value: int | None, field: str, *, default: int, minimum: int, maximum: int) -> int:
    """A bounded integer knob with a stated default."""
    if value is None:
        return default
    return validation.require_int(value, field, minimum=minimum, maximum=maximum)


def scaled_x100(numerator: int, denominator: int) -> int | None:
    """``numerator / denominator`` scaled by 100, half up, or None."""
    if denominator == 0:
        return None
    sign = -1 if (numerator < 0) != (denominator < 0) else 1
    top, bottom = abs(numerator) * 100, abs(denominator)
    return sign * ((2 * top + bottom) // (2 * bottom))


def pct_x100(part: int, whole: int) -> int | None:
    """A share as hundredths of a percent (9063 means 90.63%)."""
    return scaled_x100(part * 100, whole)


def stamp(day: date | None) -> str | None:
    """A window bound as stored text, keeping an open bound open."""
    return day.isoformat() if day is not None else None


def bounds(
    start: date | None, end: date | None
) -> tuple[str | None, str | None, str | None, str | None]:
    """Window bounds bound twice, for the ``(? IS NULL OR col >= ?)`` idiom.

    Every ops report binds each end twice -- once for the null
    check, once for the comparison -- so the quadruple is stated
    here instead of at every query site.
    """
    return stamp(start), stamp(start), stamp(end), stamp(end)


def window_bounds(
    from_on: str | None, to_on: str | None
) -> tuple[date | None, date | None, tuple[str | None, str | None, str | None, str | None]]:
    """A parsed window with its query bounds, the report opening pair."""
    start, end = window(from_on, to_on)
    return start, end, bounds(start, end)


def windowed(
    start: date | None, end: date | None, attention: int, **fields: object
) -> dict[str, object]:
    """A windowed report payload: bounds, fields, attention last."""
    return {"from_on": stamp(start), "to_on": stamp(end), **fields, "attention": attention}


def dated(day: date, attention: int, **fields: object) -> dict[str, object]:
    """An as-of report payload: the day, fields, attention last."""
    return {"as_of": day.isoformat(), **fields, "attention": attention}


def due_state(days: int) -> str:
    """Forecast bucket for a due date ``days`` from the report day."""
    if days < 0:
        return "overdue"
    if days <= 7:
        return "due_7"
    if days <= 30:
        return "due_30"
    return "due_90" if days <= 90 else "beyond"


def sort_due(entries: list[dict[str, object]], *tie_keys: str) -> None:
    """Sort forecast entries by days until due, undated last."""
    entries.sort(
        key=lambda entry: (
            entry["days_until_due"] is None,
            int(str(entry["days_until_due"])) if entry["days_until_due"] is not None else 0,
            *(str(entry[key]) for key in tie_keys),
        )
    )
