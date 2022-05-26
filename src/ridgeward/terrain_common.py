"""Shared mechanics for the boundary and terrain-park modules."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from ridgeward import members, records, timeutil
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store


def active_member_id(conn: sqlite3.Connection, code: str, role: str) -> int:
    """Resolve a member who must be active to do terrain work."""
    member = members.get_member(conn, code)
    if member["status"] != "active":
        raise ConflictError(
            f"{role} {member['code']} is {member['status']}, not active",
            code="member_not_active",
        )
    return int(str(member["id"]))


def past_date(value: str | None, field: str) -> date:
    """An optional date defaulting to today, never in the future."""
    when = timeutil.parse_date(value, field) if value else timeutil.today_utc()
    if when > timeutil.today_utc():
        raise ValidationError(f"{field} must not be in the future", code="date_in_future")
    return when


def overdue_days(due_on: str, as_of: date) -> int:
    """Whole days a due date is past ``as_of``; zero when not overdue."""
    return max(0, (as_of - timeutil.parse_stored_date(due_on)).days)


def grouped_counts(conn: sqlite3.Connection, sql: str) -> dict[str, int]:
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
    *,
    table: str,
    entity: str,
    record: dict[str, object],
    updates: dict[str, object],
) -> None:
    """Apply a validated field update with audit, refusing no-ops.

    Column names come only from the caller's fixed update dict, never
    from user input; values stay bound parameters.
    """
    if not updates:
        raise ValidationError("nothing to update", code="no_changes")
    if all(record[key] == value for key, value in updates.items()):
        raise ValidationError(
            f"{entity} {record['code']} already has those values", code="no_changes"
        )
    assignments = ", ".join(f"{key} = ?" for key in updates)
    store.conn.execute(
        f"UPDATE {table} SET {assignments}, updated_at = ? WHERE id = ?",
        (*updates.values(), timeutil.now_stamp(), record["id"]),
    )
    store.audit(
        actor,
        "update",
        entity,
        records.record_id(record),
        {"code": record["code"], "fields": sorted(updates)},
    )
