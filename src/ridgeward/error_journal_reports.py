"""Aggregate error-journal reports: summary and daily trend.

The journal itself (``error_journal``) records and lists
refusals; these reports answer what keeps failing -- counts
by code, command, and actor over a trailing window, and the
zero-filled daily series a dashboard consumes. Internal
errors are broken out separately in both: they are bugs, not
operator refusals.
"""

from __future__ import annotations

from datetime import timedelta

from ridgeward import records, timeutil, validation
from ridgeward.error_journal import MAX_RETENTION_DAYS, MAX_TREND_DAYS


def _window(days: int) -> tuple[int, str]:
    clean_days = validation.require_int(days, "days", minimum=1, maximum=MAX_RETENTION_DAYS)
    since = timeutil.format_datetime(timeutil.now_utc() - timedelta(days=clean_days))
    return clean_days, since


def _grouped(conn: records.Connection, column: str, since: str) -> list[dict[str, object]]:
    name = records.require_identifier(column)
    return records.list_rows(
        conn,
        f"SELECT {name}, COUNT(*) AS events, MIN(at) AS first_at, MAX(at) AS last_at, "
        "COUNT(DISTINCT substr(at, 1, 10)) AS active_days FROM error_events "
        f"WHERE at >= ? GROUP BY {name} ORDER BY events DESC, {name}",
        (since,),
        (name, "events", "first_at", "last_at", "active_days"),
    )


def summary(conn: records.Connection, *, days: int = 30) -> dict[str, object]:
    """Counts by code, command, and actor over a trailing window.

    Internal errors are broken out separately: they are bugs, not
    operator refusals, and must never hide inside the refusal totals.
    Each group also states its first and last sighting and on how
    many distinct days it recurred, so one bad afternoon reads
    differently from a refusal that returns every morning.
    """
    clean_days, since = _window(days)
    row = conn.execute(
        "SELECT COUNT(*) AS total, MIN(at) AS first_at, MAX(at) AS last_at, "
        "SUM(CASE WHEN exit_code = 1 THEN 1 ELSE 0 END) AS negative_answers, "
        "SUM(CASE WHEN exit_code = 2 THEN 1 ELSE 0 END) AS unusable_input, "
        "SUM(CASE WHEN code = 'internal_error' THEN 1 ELSE 0 END) AS internal_errors "
        "FROM error_events WHERE at >= ?",
        (since,),
    ).fetchone()
    return {
        "days": clean_days,
        "since": since,
        "total": int(row["total"]),
        "negative_answers": int(row["negative_answers"] or 0),
        "unusable_input": int(row["unusable_input"] or 0),
        "internal_errors": int(row["internal_errors"] or 0),
        "first_at": row["first_at"],
        "last_at": row["last_at"],
        "by_code": _grouped(conn, "code", since),
        "by_command": _grouped(conn, "command", since),
        "by_actor": _grouped(conn, "actor", since),
    }


def trend(conn: records.Connection, *, days: int = 14) -> dict[str, object]:
    """Daily error counts over a trailing window, quiet days included.

    A summary total cannot show whether refusals are rising, falling,
    or spiked on one bad day; the zero-filled series can, and it is
    the shape a dashboard or alert threshold consumes.
    """
    clean_days = validation.require_int(days, "days", minimum=1, maximum=MAX_TREND_DAYS)
    end = timeutil.today_utc()
    start = end - timedelta(days=clean_days - 1)
    rows = records.list_rows(
        conn,
        "SELECT substr(at, 1, 10) AS day, COUNT(*) AS events, "
        "SUM(CASE WHEN exit_code = 1 THEN 1 ELSE 0 END) AS negative_answers, "
        "SUM(CASE WHEN exit_code = 2 THEN 1 ELSE 0 END) AS unusable_input, "
        "SUM(CASE WHEN code = 'internal_error' THEN 1 ELSE 0 END) AS internal_errors "
        "FROM error_events WHERE substr(at, 1, 10) BETWEEN ? AND ? GROUP BY day",
        (timeutil.format_date(start), timeutil.format_date(end)),
        ("day", "events", "negative_answers", "unusable_input", "internal_errors"),
    )
    by_day = {str(row["day"]): row for row in rows}
    series: list[dict[str, object]] = []
    for offset in range(clean_days):
        day = timeutil.format_date(start + timedelta(days=offset))
        found = by_day.get(day)
        series.append(
            {
                "day": day,
                "events": int(str(found["events"])) if found else 0,
                "negative_answers": int(str(found["negative_answers"] or 0)) if found else 0,
                "unusable_input": int(str(found["unusable_input"] or 0)) if found else 0,
                "internal_errors": int(str(found["internal_errors"] or 0)) if found else 0,
            }
        )
    busiest = max(series, key=lambda entry: int(str(entry["events"])))
    return {
        "days": clean_days,
        "from_day": timeutil.format_date(start),
        "to_day": timeutil.format_date(end),
        "total": sum(int(str(entry["events"])) for entry in series),
        "busiest_day": busiest["day"] if int(str(busiest["events"])) else None,
        "days_with_errors": sum(1 for entry in series if int(str(entry["events"]))),
        "internal_error_days": sum(1 for entry in series if int(str(entry["internal_errors"]))),
        "series": series,
    }
