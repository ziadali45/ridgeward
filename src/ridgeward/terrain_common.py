"""Shared mechanics for the boundary and terrain-park modules."""

from __future__ import annotations

from datetime import date, datetime

from ridgeward import records, timeutil
from ridgeward.errors import ValidationError
from ridgeward.store import Store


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


def apply_updates(
    store: Store,
    actor: str,
    table: str,
    entity: str,
    record: dict[str, object],
    updates: dict[str, object],
) -> None:
    """Apply a validated field update with audit, refusing no-ops.

    Column names come only from the caller's fixed update dict, never
    from user input, and are identifier-checked with the table
    name; values stay bound parameters.
    """
    records.require_identifier(table, "table")
    for key in updates:
        records.require_identifier(key)
    if not updates:
        raise ValidationError("nothing to update", code="no_changes")
    if all(record[key] == value for key, value in updates.items()):
        raise ValidationError(
            f"{entity} {record['code']} already has those values", code="no_changes"
        )
    audited_update(
        store,
        actor,
        table=table,
        entity=entity,
        record=record,
        updates=updates,
        detail={"code": record["code"], "fields": sorted(updates)},
    )


def audited_update(
    store: Store,
    actor: str,
    *,
    table: str,
    entity: str,
    record: dict[str, object],
    updates: dict[str, object],
    detail: dict[str, object],
    action: str = "update",
) -> None:
    """One audited field update that always lands.

    Unlike ``apply_updates`` there is no no-op refusal: the
    caller has already earned the change (a repriced booking, a
    completed milestone, a guest transition), and the audit
    detail states the figures that matter beside the field
    list. Column names come only from the caller's fixed update
    dict, never from user input; values stay bound parameters.
    """
    assignments = ", ".join(f"{key} = ?" for key in updates)
    store.execute_audited(
        actor,
        action,
        entity,
        records.record_id(record),
        f"UPDATE {table} SET {assignments}, updated_at = ? WHERE id = ?",
        (*updates.values(), timeutil.now_stamp(), records.record_id(record)),
        detail,
    )
