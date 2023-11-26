"""Local error journal: aggregate visibility over typed CLI errors.

The audit trail records successful mutations; this journal records
refusals. Together they answer both "what changed" and "what keeps
failing" without shipping operational data to a third-party tracker:
the database file is the only store, and pruning is explicit and
audited like any other mutation.
"""

from __future__ import annotations

from datetime import timedelta

from ridgeward import records, timeutil, validation
from ridgeward.store import Store

_FIELDS = ("id", "at", "code", "exit_code", "command", "actor", "message")
MAX_LIMIT = 500
MAX_RETENTION_DAYS = 3650


def record(
    conn: records.Connection,
    *,
    code: str,
    exit_code: int,
    command: str,
    actor: str,
    message: str,
) -> None:
    """Append one error event. Runs on the caller's connection."""
    conn.execute(
        "INSERT INTO error_events(at, code, exit_code, command, actor, message) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            timeutil.now_stamp(),
            code[:64],
            exit_code,
            command[:64],
            actor[:120],
            message[:500],
        ),
    )


def list_events(
    conn: records.Connection,
    *,
    code: str | None = None,
    command: str | None = None,
    actor: str | None = None,
    exit_code: int | None = None,
    since: str | None = None,
    limit: int = 50,
) -> list[dict[str, object]]:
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
    return records.list_rows(
        conn,
        "SELECT * FROM error_events WHERE (? IS NULL OR code = ?) "
        "AND (? IS NULL OR command = ?) AND (? IS NULL OR actor = ?) "
        "AND (? IS NULL OR exit_code = ?) AND (? IS NULL OR at >= ?) "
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
        f"SELECT {name}, COUNT(*) AS events, MAX(at) AS last_at FROM error_events "
        f"WHERE at >= ? GROUP BY {name} ORDER BY events DESC, {name}",
        (since,),
        (name, "events", "last_at"),
    )


def summary(conn: records.Connection, *, days: int = 30) -> dict[str, object]:
    """Counts by code, command, and actor over a trailing window.

    Internal errors are broken out separately: they are bugs, not
    operator refusals, and must never hide inside the refusal totals.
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
