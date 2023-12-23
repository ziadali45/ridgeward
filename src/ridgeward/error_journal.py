"""Local error journal: aggregate visibility over typed CLI errors.

The audit trail records successful mutations; this journal records
refusals. Together they answer both "what changed" and "what keeps
failing" without shipping operational data to a third-party tracker:
the database file is the only store, and pruning is explicit and
audited like any other mutation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from ridgeward import records, timeutil, validation
from ridgeward.errors import ValidationError
from ridgeward.store import Store

_FIELDS = ("id", "at", "code", "exit_code", "command", "actor", "message")
MAX_LIMIT = 500
MAX_RETENTION_DAYS = 3650
MAX_TREND_DAYS = 366


@dataclass(frozen=True)
class ErrorEvent:
    """One refusal as the journal stores it, field widths included.

    The CLI builds this once at the failure site; the journal owns
    the column widths, so truncation is stated here and nowhere
    else, and no caller can journal a shape the table cannot hold.
    """

    code: str
    exit_code: int
    command: str
    actor: str
    message: str

    def row(self) -> tuple[str, str, int, str, str, str]:
        """The insert row, stamped now and cut to the column widths."""
        return (
            timeutil.now_stamp(),
            self.code[:64],
            self.exit_code,
            self.command[:64],
            self.actor[:120],
            self.message[:500],
        )


def record(conn: records.Connection, event: ErrorEvent) -> None:
    """Append one error event. Runs on the caller's connection."""
    conn.execute(
        "INSERT INTO error_events(at, code, exit_code, command, actor, message) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        event.row(),
    )


def list_events(
    conn: records.Connection,
    *,
    code: str | None = None,
    command: str | None = None,
    actor: str | None = None,
    exit_code: int | None = None,
    since: str | None = None,
    until: str | None = None,
    limit: int = 50,
) -> list[dict[str, object]]:
    """Recent events, newest first, inside an optional time window.

    The window is half-open -- ``since`` inclusive, ``until``
    exclusive -- so adjacent windows tile without double-counting
    the boundary event, and an empty or backwards window is a
    caller error rather than an empty list.
    """
    clean_limit = validation.require_int(limit, "limit", minimum=1, maximum=MAX_LIMIT)
    clean_code = validation.optional_text(code, "code", max_length=64) or None
    clean_command = validation.optional_text(command, "command", max_length=64) or None
    clean_actor = validation.optional_text(actor, "actor", max_length=120) or None
    clean_exit = (
        None
        if exit_code is None
        else validation.require_int(exit_code, "exit_code", minimum=1, maximum=2)
    )
    since_stamp = None
    if since:
        since_stamp = timeutil.format_datetime(timeutil.parse_datetime(since, "since"))
    until_stamp = None
    if until:
        until_stamp = timeutil.format_datetime(timeutil.parse_datetime(until, "until"))
    if since_stamp is not None and until_stamp is not None and until_stamp <= since_stamp:
        raise ValidationError("--until must be after --since", code="invalid_window")
    return records.list_rows(
        conn,
        "SELECT * FROM error_events WHERE (? IS NULL OR code = ?) "
        "AND (? IS NULL OR command = ?) AND (? IS NULL OR actor = ?) "
        "AND (? IS NULL OR exit_code = ?) AND (? IS NULL OR at >= ?) "
        "AND (? IS NULL OR at < ?) "
        "ORDER BY at DESC, id DESC LIMIT ?",
        (
            clean_code,
            clean_code,
            clean_command,
            clean_command,
            clean_actor,
            clean_actor,
            clean_exit,
            clean_exit,
            since_stamp,
            since_stamp,
            until_stamp,
            until_stamp,
            clean_limit,
        ),
        _FIELDS,
    )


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
        "internal_error_days": sum(
            1 for entry in series if int(str(entry["internal_errors"]))
        ),
        "series": series,
    }


def prune(store: Store, actor: str, *, older_than_days: int) -> dict[str, object]:
    """Delete events older than the retention window, audited."""
    clean_days = validation.require_int(
        older_than_days, "older_than_days", minimum=1, maximum=MAX_RETENTION_DAYS
    )
    cutoff = timeutil.format_datetime(timeutil.now_utc() - timedelta(days=clean_days))
    with store.write_transaction():
        cursor = store.conn.execute("DELETE FROM error_events WHERE at < ?", (cutoff,))
        deleted = int(cursor.rowcount)
        store.audit(
            actor,
            "prune",
            "error_journal",
            None,
            {"older_than_days": clean_days, "deleted": deleted},
        )
    return {"older_than_days": clean_days, "cutoff": cutoff, "deleted": deleted}
