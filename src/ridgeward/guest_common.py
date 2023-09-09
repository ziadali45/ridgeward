"""Shared mechanics for the guest-services modules.

Exact whole-minute arithmetic between stored timestamps, the
proof-text normalization a lost-property claim is matched by, and
the audited transition tail every guest mutation ends with. The
integer field accessor is reused from ``ticketing_common`` rather
than copied: it is the same rule under a second name.
"""

from __future__ import annotations

from datetime import date, datetime

from ridgeward import records, terrain_common, ticketing_common, timeutil
from ridgeward.errors import ValidationError
from ridgeward.store import Store

num = ticketing_common.num


def normalize_proof(text: str) -> str:
    """A distinguishing detail or claim proof, matchably normalized.

    Case and whitespace runs are presentation, not proof, so both
    sides of the comparison fold them away; every other character
    must match exactly.
    """
    return " ".join(text.lower().split())


def ceil_div(numerator: int, denominator: int) -> int:
    """Whole units needed to cover a count, rounding any part up."""
    return -(-numerator // denominator)


def minutes_between(start: datetime, end: datetime) -> int:
    """Whole minutes from ``start`` to ``end``; negative if reversed."""
    return int((end - start).total_seconds()) // 60


def overdue_minutes(due_at: str, as_of: datetime) -> int:
    """Whole minutes a stored deadline is past ``as_of``; zero if not."""
    return max(0, minutes_between(timeutil.parse_stored_datetime(due_at), as_of))


def past_datetime(value: str | None, field: str) -> datetime:
    """An event timestamp defaulting to now, never in the future."""
    return terrain_common.event_datetime(value, field)


def as_of_datetime(value: str | None) -> datetime:
    """A report as-of timestamp defaulting to now; future is allowed."""
    return timeutil.parse_datetime(value, "as_of") if value else timeutil.now_utc()


def require_not_before(moment: datetime, floor: datetime, field: str, floor_label: str) -> None:
    """Refuse an outcome timestamped before the event it answers."""
    if moment < floor:
        raise ValidationError(
            f"{field} {timeutil.format_datetime(moment)} is before {floor_label} "
            f"{timeutil.format_datetime(floor)}",
            code="timestamp_out_of_order",
        )


def transition(
    store: Store,
    actor: str,
    record: dict[str, object],
    action: str,
    updates: dict[str, object],
    detail: dict[str, object],
    *,
    table: str,
    entity: str,
) -> None:
    """Apply one validated guest mutation with its audit entry.

    Column names come only from the caller's fixed update dict,
    never from user input, and are identifier-checked with the
    table name; values stay bound parameters. The caller
    has already earned the move (state checks, proof, ratio, SLA);
    this is only the write-and-audit tail they all share. Runs
    inside the caller's write transaction.
    """
    records.require_identifier(table, "table")
    for key in updates:
        records.require_identifier(key)
    assignments = ", ".join(f"{key} = ?" for key in updates)
    store.execute_audited(
        actor,
        action,
        entity,
        records.record_id(record),
        f"UPDATE {table} SET {assignments}, updated_at = ? WHERE id = ?",
        (*updates.values(), timeutil.now_stamp(), record["id"]),
        detail,
    )


def stored_date(value: object) -> date:
    """A stored ISO date field of a record dict as a ``date``."""
    return timeutil.parse_stored_date(str(value))


def stored_datetime(value: object) -> datetime:
    """A stored ISO datetime field of a record dict as a ``datetime``."""
    return timeutil.parse_stored_datetime(str(value))
