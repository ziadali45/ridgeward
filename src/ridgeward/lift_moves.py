"""Lift operation moves: close, set status, safety stop.

Split from ``lifts_common``: the audited operation moves
and event inserts; inspection state and fetch helpers
stay there."""

from __future__ import annotations

from datetime import datetime

from ridgeward import records, timeutil
from ridgeward.errors import ValidationError
from ridgeward.lifts_common import date_range, get_lift, minutes_between
from ridgeward.store import Store


def close_open_operation(
    store: Store, actor: str, lift: dict[str, object], *, at: datetime, reason: str
) -> bool:
    """Close a running lift's day at ``at``; False when none is open.

    An active wind hold ends at the same instant. The stop time must
    fall after opening and on the opening day, so a backdated safety
    stop can never rewrite a day that already ran.
    """
    row = store.conn.execute(
        "SELECT id, opened_at FROM lift_operations WHERE lift_id = ? AND status = 'open'",
        (lift["id"],),
    ).fetchone()
    if row is None:
        return False
    opened = timeutil.parse_stored_datetime(str(row["opened_at"]))
    if at <= opened or at.date() != opened.date():
        raise ValidationError(
            f"stop time must be after the {row['opened_at']} opening, on the same day",
            code="invalid_interval",
        )
    stamp = timeutil.format_datetime(at)
    hold = store.conn.execute(
        "SELECT id, started_at FROM lift_holds WHERE operation_id = ? AND ended_at IS NULL",
        (row["id"],),
    ).fetchone()
    if hold is not None:
        if at <= timeutil.parse_stored_datetime(str(hold["started_at"])):
            raise ValidationError(
                "stop time must be after the active wind hold started",
                code="invalid_interval",
            )
        store.conn.execute(
            "UPDATE lift_holds SET ended_at = ?, updated_at = ? WHERE id = ?",
            (stamp, timeutil.now_stamp(), hold["id"]),
        )
    store.execute_audited(
        actor,
        "close",
        "lift_operation",
        int(row["id"]),
        "UPDATE lift_operations SET status = 'closed', closed_at = ?, "
        "close_reason = ?, updated_at = ? WHERE id = ?",
        (stamp, reason, timeutil.now_stamp(), row["id"]),
        {"lift": lift["code"], "reason": reason, "minutes": minutes_between(opened, at)},
    )
    return True


def set_status(
    store: Store, actor: str, lift: dict[str, object], status: str, *, reason: str
) -> None:
    """Move a lift's stored status with audit; no-op when already there."""
    if lift["status"] == status:
        return
    store.execute_audited(
        actor,
        "status",
        "lift",
        records.record_id(lift),
        "UPDATE lifts SET status = ?, updated_at = ? WHERE id = ?",
        (status, timeutil.now_stamp(), lift["id"]),
        {"code": lift["code"], "from": lift["status"], "to": status, "reason": reason},
    )
    lift["status"] = status


def safety_stop(
    store: Store,
    actor: str,
    lift: dict[str, object],
    *,
    to_status: str,
    at: datetime,
    reason: str,
) -> None:
    """Stop a lift for safety: close its day if running, then set status."""
    if lift["status"] == "operating":
        close_open_operation(store, actor, lift, at=at, reason=reason)
    set_status(store, actor, lift, to_status, reason=reason)


def lift_pk(conn: records.Connection, lift_code: str | None) -> int | None:
    """A lift filter code as its id, or None for no filter."""
    if not lift_code:
        return None
    return records.record_id(get_lift(conn, lift_code))


def period_params(from_on: str | None, to_on: str | None) -> tuple[str | None, str | None]:
    """An optional report period as ISO day strings for SQL bounds."""
    from_day, to_day = date_range(from_on, to_on)
    return (
        from_day.isoformat() if from_day else None,
        to_day.isoformat() if to_day else None,
    )


def insert_event(
    store: Store,
    actor: str,
    action: str,
    entity: str,
    sql: str,
    values: tuple[object, ...],
    detail: dict[str, object],
) -> int:
    """Insert one event row with the shared created/updated tail.

    Check, inspection, operation, and hold inserts all end in equal
    created/updated stamps audited with a detail dict; the literal SQL
    (ending ``created_at, updated_at)``) and values stay at the call
    site, only the stamp tail lives here.
    """
    stamp = timeutil.now_stamp()
    return store.insert_audited(actor, action, entity, sql, (*values, stamp, stamp), detail)
