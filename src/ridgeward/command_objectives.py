"""Operational period objectives: met or explicitly dropped.

Split from command_periods, which keeps the periods themselves.
A period cannot close while objectives are still open, so each
objective stated here is met or dropped on the record, never
silently forgotten when the period ends.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab
from ridgeward.command_periods import get_period
from ridgeward.errors import ConflictError, NotFoundError, ValidationError
from ridgeward.store import Store

_OBJECTIVE_FIELDS = ("id", "period_id", "text", "priority", "status")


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
        period = get_period(store.conn, post_code, number)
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
        store.execute_audited(
            actor,
            "objective_status",
            "command_post",
            None,
            "UPDATE period_objectives SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), clean_id),
            {"objective": clean_id, "to": clean_status},
        )
    updated = store.conn.execute(
        "SELECT * FROM period_objectives WHERE id = ?", (clean_id,)
    ).fetchone()
    return records.row_dict(updated, _OBJECTIVE_FIELDS)


def list_objectives(
    conn: records.Connection, post_code: str, number: int, *, status: str | None = None
) -> list[dict[str, object]]:
    period = get_period(conn, post_code, number)
    clean_status = validation.optional_choice(status, "status", vocab.OBJECTIVE_STATUSES)
    return records.list_rows(
        conn,
        "SELECT * FROM period_objectives WHERE period_id = ? "
        "AND (? IS NULL OR status = ?) ORDER BY id",
        (period["id"], clean_status, clean_status),
        _OBJECTIVE_FIELDS,
    )
