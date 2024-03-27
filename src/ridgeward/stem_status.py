"""Audited status moves and unique-member lookup.

Split from ``stem_registers``: moving one coded row status
with its audit detail, and resolving a unique member by
code; the stem register mechanics stay there."""

from __future__ import annotations

from collections.abc import Callable

from ridgeward import members, records, timeutil
from ridgeward.errors import ConflictError
from ridgeward.store import Store


def audit_status(
    store: Store,
    actor: str,
    *,
    record: dict[str, object],
    table: str,
    entity: str,
    status: str,
    reason: str,
    extra: dict[str, object] | None = None,
) -> None:
    """Move one coded row's status and reason, audited with actor.

    The table name comes only from literal call sites in the tour
    modules and is identifier-checked; every value travels as a
    bound parameter. Runs inside the caller's write transaction,
    so a departure cancellation and the booking refunds it
    cascades into commit together.
    """
    records.require_identifier(table, "table")
    store.conn.execute(
        f"UPDATE {table} SET status = ?, status_reason = ?, updated_at = ? WHERE id = ?",
        (status, reason, timeutil.now_stamp(), record["id"]),
    )
    detail: dict[str, object] = {
        "code": record["code"],
        "from": record["status"],
        "to": status,
        "reason": reason,
    }
    detail.update(extra or {})
    store.audit(actor, "status", entity, int(str(record["id"])), detail)


def unique_member(
    table: str, label: str, error_code: str, duplicate_code: str, role: str
) -> Callable[[Store, dict[str, object]], None]:
    """Prepare step linking one active member, once per register."""
    records.require_identifier(table, "table")

    def prepare(store: Store, cleaned: dict[str, object]) -> None:
        member = members.active_member(
            store.conn, str(cleaned["member_code"]), label, error_code=error_code
        )
        existing = store.conn.execute(
            f"SELECT code FROM {table} WHERE member_id = ?", (records.record_id(member),)
        ).fetchone()
        if existing is not None:
            raise ConflictError(
                f"member {member['code']} is already {role} {existing['code']}",
                code=duplicate_code,
            )
        cleaned["member_id"] = records.record_id(member)

    return prepare
