"""Shared booking status command builder for booked areas.

Split from ``tour_common``: confirming is earned through the
area check, completing stamps the settled moment, and cancelling
before the start settles through the area terms. Tour guide,
overlap, and manifest mechanics stay in ``tour_common``.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from ridgeward import dining_status, records, timeutil
from ridgeward.errors import ConflictError
from ridgeward.store import Store


def booking_status_setter(
    getter: Callable[[records.Connection, str], dict[str, object]],
    statuses: tuple[str, ...],
    transitions: dict[str, tuple[str, ...]],
    label: str,
    table: str,
    move_status: Callable[[Store, str, str, dict[str, object], str, str], None],
    *,
    confirm: Callable[[Store, dict[str, object]], None],
    cancel: Callable[[Store, str, dict[str, object], str, datetime, datetime], dict[str, object]],
    other: Callable[[Store, str, dict[str, object], str, str, datetime], dict[str, object]]
    | None = None,
    complete_guard: Callable[[dict[str, object], datetime, datetime], None] | None = None,
) -> Callable[..., dict[str, object]]:
    """Build one booking status command from its area rules.

    Confirming is earned through the area confirm check,
    completing stamps the settled moment, cancelling before
    the start settles through the area terms, and any other
    terminal status settles through its own callback. The table
    name is identifier-checked when the setter is built, before
    any command can reach the settled-stamp update.
    """
    records.require_identifier(table, "table")

    def set_booking_status(
        store: Store,
        actor: str,
        code: str,
        status: str,
        *,
        settled_at_text: str | None = None,
        reason: str | None = None,
    ) -> dict[str, object]:
        clean_status, clean_reason, settled_at = dining_status.booking_status_prologue(
            status, statuses, reason, settled_at_text
        )
        extra: dict[str, object] = {}
        with store.write_transaction():
            booking = getter(store.conn, code)
            records.require_transition(transitions, booking, clean_status, label)
            starts = timeutil.parse_stored_datetime(str(booking["starts_at"]))
            if clean_status in ("confirmed", "completed"):
                if clean_status == "confirmed":
                    confirm(store, booking)
                if clean_status == "completed" and complete_guard is not None:
                    complete_guard(booking, settled_at, starts)
                move_status(store, actor, "booking", booking, clean_status, clean_reason)
                if clean_status == "completed":
                    store.conn.execute(
                        f"UPDATE {table} SET settled_at = ? WHERE id = ?",
                        (timeutil.format_datetime(settled_at), booking["id"]),
                    )
            elif clean_status == "cancelled":
                if settled_at >= starts:
                    raise ConflictError(
                        f"booking {booking['code']} cannot cancel at or after "
                        f"the {booking['starts_at']} start",
                        code="cancellation_after_start",
                    )
                extra = cancel(store, actor, booking, clean_reason, settled_at, starts)
            elif other is not None:
                extra = other(store, actor, booking, clean_status, clean_reason, settled_at)
        settled = getter(store.conn, code)
        settled.update(extra)
        return settled

    return set_booking_status
