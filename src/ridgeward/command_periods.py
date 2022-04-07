"""Operational periods and their objectives.

Periods are numbered sequentially per command post, never overlap, run
at most 24 hours, and only one is active at a time. A period cannot
close while objectives are still open: each objective is met or
explicitly dropped, never silently forgotten.
"""

from __future__ import annotations

import sqlite3

from ridgeward import command, records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, NotFoundError, ValidationError
from ridgeward.store import Store

_PERIOD_SELECT = (
    "SELECT op.*, p.code AS post_code FROM operational_periods op "
    "JOIN command_posts p ON p.id = op.post_id "
)
_PERIOD_FIELDS = ("id", "post_code", "number", "starts_at", "ends_at", "status")
_OBJECTIVE_FIELDS = ("id", "period_id", "text", "priority", "status")


_PERIOD_SELECT = (
    "SELECT op.*, p.code AS post_code FROM operational_periods op "
    "JOIN command_posts p ON p.id = op.post_id "
)

_PERIOD_FIELDS = ("id", "post_code", "number", "starts_at", "ends_at", "status")

_OBJECTIVE_FIELDS = ("id", "period_id", "text", "priority", "status")


def add_period(
    store: Store, actor: str, *, post_code: str, starts_at: str, ends_at: str
) -> dict[str, object]:
    starts = timeutil.parse_datetime(starts_at, "starts_at")
    ends = timeutil.parse_datetime(ends_at, "ends_at")
    if ends <= starts:
        raise ValidationError("ends_at must follow starts_at", code="period_window_invalid")
    if (ends - starts).total_seconds() > 24 * 3600:
        raise ValidationError("an operational period is at most 24 hours", code="period_too_long")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        post = command.get_post(store.conn, post_code)
        if post["status"] == "demobilized":
            raise ConflictError(
                f"command post {post['code']} is demobilized", code="command_post_demobilized"
            )
        overlap = store.conn.execute(
            "SELECT number FROM operational_periods WHERE post_id = ? "
            "AND starts_at < ? AND ends_at > ? ORDER BY number LIMIT 1",
            (post["id"], timeutil.format_datetime(ends), timeutil.format_datetime(starts)),
        ).fetchone()
        if overlap is not None:
            raise ConflictError(
                f"period overlaps operational period {overlap['number']} at {post['code']}",
                code="period_overlap",
            )
        row = store.conn.execute(
            "SELECT COALESCE(MAX(number), 0) AS n FROM operational_periods WHERE post_id = ?",
            (post["id"],),
        ).fetchone()
        number = int(row["n"]) + 1
        new_id = records.insert(
            store.conn,
            "INSERT INTO operational_periods(post_id, number, starts_at, ends_at, status, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, 'planned', ?, ?)",
            (
                post["id"],
                number,
                timeutil.format_datetime(starts),
                timeutil.format_datetime(ends),
                stamp,
                stamp,
            ),
        )
        store.audit(
            actor,
            "add_period",
            "command_post",
            records.record_id(post),
            {"code": post["code"], "number": number},
        )
    period = store.conn.execute(_PERIOD_SELECT + "WHERE op.id = ?", (new_id,)).fetchone()
    return records.row_dict(period, _PERIOD_FIELDS)


def _get_period(conn: sqlite3.Connection, post_code: str, number: int) -> dict[str, object]:
    clean_number = validation.require_int(number, "number", minimum=1)
    post = command.get_post(conn, post_code)
    row = conn.execute(
        _PERIOD_SELECT + "WHERE op.post_id = ? AND op.number = ?", (post["id"], clean_number)
    ).fetchone()
    if row is None:
        raise NotFoundError(
            f"command post {post['code']} has no operational period {clean_number}",
            code="period_not_found",
        )
    return records.row_dict(row, _PERIOD_FIELDS)


def set_period_status(
    store: Store, actor: str, *, post_code: str, number: int, status: str
) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab.PERIOD_STATUSES)
    with store.write_transaction():
        period = _get_period(store.conn, post_code, number)
        records.require_transition(
            vocab.PERIOD_TRANSITIONS,
            str(period["status"]),
            clean_status,
            "operational period",
            str(period["number"]),
        )
        if clean_status == "active":
            active = store.conn.execute(
                "SELECT number FROM operational_periods WHERE post_id = "
                "(SELECT post_id FROM operational_periods WHERE id = ?) "
                "AND status = 'active' AND id != ?",
                (period["id"], period["id"]),
            ).fetchone()
            if active is not None:
                raise ConflictError(
                    f"operational period {active['number']} is still active; close it first",
                    code="period_already_active",
                )
        if clean_status == "closed":
            open_objectives = store.conn.execute(
                "SELECT COUNT(*) AS n FROM period_objectives "
                "WHERE period_id = ? AND status = 'open'",
                (period["id"],),
            ).fetchone()
            if int(open_objectives["n"]) > 0:
                raise ConflictError(
                    f"period {period['number']} has {open_objectives['n']} open "
                    "objective(s); mark them met or dropped before closing",
                    code="open_objectives",
                )
        store.conn.execute(
            "UPDATE operational_periods SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), period["id"]),
        )
        store.audit(
            actor,
            "period_status",
            "command_post",
            None,
            {"post": post_code, "number": period["number"], "to": clean_status},
        )
    return _get_period(store.conn, post_code, number)


def list_periods(conn: sqlite3.Connection, post_code: str) -> list[dict[str, object]]:
    post = command.get_post(conn, post_code)
    return records.list_rows(
        conn,
        _PERIOD_SELECT + "WHERE op.post_id = ? ORDER BY op.number",
        (post["id"],),
        _PERIOD_FIELDS,
    )


def add_objective(
    store: Store,
    actor: str,
    *,
    post_code: str,
    number: int,
    text: str,
    priority: str = "normal",
) -> dict[str, object]:
    clean_text = validation.require_text(text, "text", max_length=300)
    clean_priority = validation.require_choice(priority, "priority", vocab.OBJECTIVE_PRIORITIES)
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        period = _get_period(store.conn, post_code, number)
        if period["status"] == "closed":
            raise ConflictError(
                f"operational period {period['number']} is closed", code="period_closed"
            )
        new_id = records.insert(
            store.conn,
            "INSERT INTO period_objectives(period_id, text, priority, status, "
            "created_at, updated_at) VALUES (?, ?, ?, 'open', ?, ?)",
            (period["id"], clean_text, clean_priority, stamp, stamp),
        )
        store.audit(
            actor,
            "add_objective",
            "command_post",
            None,
            {"post": post_code, "number": period["number"], "priority": clean_priority},
        )
    row = store.conn.execute("SELECT * FROM period_objectives WHERE id = ?", (new_id,)).fetchone()
    return records.row_dict(row, _OBJECTIVE_FIELDS)


def set_objective_status(
    store: Store, actor: str, *, objective_id: int, status: str
) -> dict[str, object]:
    clean_id = validation.require_int(objective_id, "objective_id", minimum=1)
    clean_status = validation.require_choice(status, "status", vocab.OBJECTIVE_STATUSES)
    with store.write_transaction():
        row = store.conn.execute(
            "SELECT * FROM period_objectives WHERE id = ?", (clean_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"no objective with id {clean_id}", code="objective_not_found")
        if row["status"] != "open":
            raise ConflictError(
                f"objective {clean_id} is already {row['status']}", code="objective_closed"
            )
        if clean_status == "open":
            raise ValidationError("objective is already open", code="no_changes")
        store.conn.execute(
            "UPDATE period_objectives SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), clean_id),
        )
        store.audit(
            actor,
            "objective_status",
            "command_post",
            None,
            {"objective": clean_id, "to": clean_status},
        )
    updated = store.conn.execute(
        "SELECT * FROM period_objectives WHERE id = ?", (clean_id,)
    ).fetchone()
    return records.row_dict(updated, _OBJECTIVE_FIELDS)


def list_objectives(
    conn: sqlite3.Connection, post_code: str, number: int, *, status: str | None = None
) -> list[dict[str, object]]:
    period = _get_period(conn, post_code, number)
    clean_status = validation.optional_choice(status, "status", vocab.OBJECTIVE_STATUSES)
    return records.list_rows(
        conn,
        "SELECT * FROM period_objectives WHERE period_id = ? "
        "AND (? IS NULL OR status = ?) ORDER BY id",
        (period["id"], clean_status, clean_status),
        _OBJECTIVE_FIELDS,
    )
