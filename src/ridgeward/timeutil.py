"""Strict date and datetime parsing.

All stored datetimes are naive UTC in ``YYYY-MM-DDTHH:MM:SS`` form and all
stored dates are ISO ``YYYY-MM-DD``. Parsing refuses anything ambiguous
instead of guessing: a wrong shift time on a patrol roster is worse than a
loud error at entry time.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from ridgeward.errors import ValidationError

DATE_FORMAT = "%Y-%m-%d"
DATETIME_FORMAT = "%Y-%m-%dT%H:%M:%S"


def parse_date(value: str, field: str) -> date:
    text = value.strip()
    try:
        parsed = datetime.strptime(text, DATE_FORMAT).date()
    except ValueError:
        raise ValidationError(
            f"{field} must be a date in YYYY-MM-DD form, got {value!r}", code="invalid_date"
        ) from None
    if parsed.isoformat() != text:
        raise ValidationError(
            f"{field} must be a date in YYYY-MM-DD form, got {value!r}", code="invalid_date"
        )
    return parsed


def parse_datetime(value: str, field: str) -> datetime:
    text = value.strip()
    candidate = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        raise ValidationError(
            f"{field} must be an ISO datetime like 2026-01-15T08:30, got {value!r}",
            code="invalid_datetime",
        ) from None
    if parsed.tzinfo is not None:
        offset = parsed.utcoffset()
        if offset is None or offset != timedelta(0):
            raise ValidationError(
                f"{field} must be given in UTC, got {value!r}", code="invalid_datetime"
            )
        parsed = parsed.replace(tzinfo=None)
    if "T" not in text and " " not in text:
        raise ValidationError(
            f"{field} must include a time of day, got {value!r}", code="invalid_datetime"
        )
    return parsed.replace(microsecond=0)


def format_date(value: date) -> str:
    return value.isoformat()


def format_datetime(value: datetime) -> str:
    return value.strftime(DATETIME_FORMAT)


def parse_stored_datetime(value: str) -> datetime:
    return datetime.strptime(value, DATETIME_FORMAT)


def parse_stored_date(value: str) -> date:
    return datetime.strptime(value, DATE_FORMAT).date()


def now_utc() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)


def today_utc() -> date:
    return now_utc().date()


def now_stamp() -> str:
    """Current UTC time in stored form, for created/updated columns."""
    return format_datetime(now_utc())


def window_bounds(from_at: str | None, to_at: str | None) -> tuple[str | None, str | None]:
    """Half-open report window bounds in stored form, validated once.

    Either bound may be absent (open-ended); when both are present
    the end must be strictly after the start, because an empty or
    backwards window is a caller error, not an empty report.
    """
    start = parse_datetime(from_at, "from") if from_at else None
    finish = parse_datetime(to_at, "to") if to_at else None
    if start is not None and finish is not None and finish <= start:
        raise ValidationError("--to must be after --from", code="invalid_window")
    return (
        format_datetime(start) if start else None,
        format_datetime(finish) if finish else None,
    )


def shift_window(from_at: str, to_at: str) -> tuple[datetime, datetime]:
    """A required shift-report window, refused when empty or backwards."""
    start = parse_datetime(from_at, "from")
    end = parse_datetime(to_at, "to")
    if end <= start:
        raise ValidationError("--to must be after --from", code="shift_window_invalid")
    return start, end


def event_window(
    starts_at: str, ends_at: str, *, message: str, code: str
) -> tuple[datetime, datetime]:
    """A stated start/end pair, refused when the end is not after.

    Each area keeps its own refusal wording and code; the parse
    and the ordering rule are the same everywhere.
    """
    starts = parse_datetime(starts_at, "starts_at")
    ends = parse_datetime(ends_at, "ends_at")
    if ends <= starts:
        raise ValidationError(message, code=code)
    return starts, ends
