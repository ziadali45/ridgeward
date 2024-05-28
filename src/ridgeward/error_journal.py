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
