"""Shared mechanics for the boundary and terrain-park modules."""

from __future__ import annotations

from datetime import date, datetime

from ridgeward import records, timeutil
from ridgeward.errors import ValidationError


def past_date(value: str | None, field: str) -> date:
    """An optional date defaulting to today, never in the future."""
    when = timeutil.parse_date(value, field) if value else timeutil.today_utc()
    if when > timeutil.today_utc():
        raise ValidationError(f"{field} must not be in the future", code="date_in_future")
    return when


def overdue_days(due_on: str, as_of: date) -> int:
    """Whole days a due date is past ``as_of``; zero when not overdue."""
    return max(0, (as_of - timeutil.parse_stored_date(due_on)).days)


def grouped_counts(conn: records.Connection, sql: str) -> dict[str, int]:
    """A ``SELECT key, COUNT(*)`` grouped count as a plain dict."""
    return {str(row[0]): int(row[1]) for row in conn.execute(sql).fetchall()}


def as_of_date(value: str | None) -> date:
    """A report as-of date defaulting to today; future is allowed."""
    return timeutil.parse_date(value, "as_of") if value else timeutil.today_utc()


def event_datetime(value: str | None, field: str) -> datetime:
    """A check/inspection timestamp defaulting to now, never future."""
    when = timeutil.parse_datetime(value, field) if value else timeutil.now_utc()
    if when > timeutil.now_utc():
        raise ValidationError(f"{field} must not be in the future", code="date_in_future")
    return when


# The audited-update tail lives in ``records`` now: every area
# uses it, not only terrain. These aliases keep terrain call
# sites reading the same until they move over.
apply_updates = records.apply_updates
audited_update = records.audited_update
