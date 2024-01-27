"""Housekeeping task outcomes: turnover raising and status moves.

Check-out raises its turnover task in the same transaction that
dirties the room. A task is worked ``pending -> in_progress ->
cleaned`` and then inspected: a pass is the only thing that can
earn a dirty room its ``ready`` status, and a failure returns the
task to ``pending`` with the reason stated and the attempt counted.
Task creation and listing stay in ``lodge_housekeeping``.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.lodge_common import move_status, register
from ridgeward.lodge_housekeeping import get_task
from ridgeward.lodge_rooms import get_room
from ridgeward.store import Store
from ridgeward.vocab_lodge import (
    HOUSEKEEPING_LIVE_STATUSES,
    HOUSEKEEPING_STATUSES,
    HOUSEKEEPING_TRANSITIONS,
    MAX_ACTUAL_MINUTES,
    TURNOVER_ESTIMATED_MINUTES,
)


def raise_turnover(
    store: Store,
    actor: str,
    room: dict[str, object],
    reservation: dict[str, object],
    due_on: str,
) -> str | None:
    """The check-out turnover task, unless one is already live.

    Runs inside the check-out transaction. The code derives
    from the reservation, suffixed until free, so the board
    shows which departure dirtied the room.
    """
    live = ", ".join(f"'{status}'" for status in HOUSEKEEPING_LIVE_STATUSES)
    existing = store.conn.execute(
        f"SELECT code FROM lodge_housekeeping_tasks WHERE room_id = ? "
        f"AND kind = 'turnover' AND status IN ({live}) ORDER BY id",
        (room["id"],),
    ).fetchone()
    if existing is not None:
        return str(existing["code"])
    base = f"HK-{reservation['code']}"[:32]
    code, suffix = base, 2
    while (
        store.conn.execute(
            "SELECT id FROM lodge_housekeeping_tasks WHERE code = ?", (code,)
        ).fetchone()
        is not None
    ):
        code = f"{base[:29]}-{suffix}"
        suffix += 1
    register(
        store,
        actor,
        "housekeeping",
        code,
        columns=(
            "code room_id reservation_id kind priority status assigned_to due_on "
            "estimated_minutes notes "
        ),
        literals={
            "kind": "turnover",
            "priority": "high",
            "status": "pending",
            "assigned_to": "",
            "notes": "",
        },
        values=(code, room["id"], reservation["id"], due_on, TURNOVER_ESTIMATED_MINUTES),
    )
    return code


def set_task_status(
    store: Store,
    actor: str,
    code: str,
    status: str,
    *,
    at: str | None = None,
    reason: str | None = None,
    actual_minutes: int | None = None,
    assigned_to: str | None = None,
) -> dict[str, object]:
    """Start, clean, inspect, fail, or cancel a housekeeping task.

    Inspection is the earned step: passing a cleaned task
    readies a dirty room in the same transaction, failing it
    returns the task to ``pending`` with the attempt counted,
    and neither outcome can be asserted by skipping cleaning.
    """
    clean_status = validation.require_choice(status, "status", HOUSEKEEPING_STATUSES)
    when = dc.moment(at, "at")
    actual = validation.optional_int(
        actual_minutes, "actual_minutes", minimum=1, maximum=MAX_ACTUAL_MINUTES
    )
    with store.write_transaction():
        task = get_task(store.conn, code)
        records.require_transition(
            HOUSEKEEPING_TRANSITIONS, task, clean_status, "lodge housekeeping task"
        )
        failed = clean_status == "pending" and task["status"] == "cleaned"
        clean_reason = (
            dc.require_reason(reason, "fail a housekeeping inspection")
            if failed
            else dc.require_reason(reason, "cancel a housekeeping task")
            if clean_status == "cancelled"
            else validation.optional_text(reason, "reason", max_length=300)
        )
        extra: dict[str, object] = {}
        if clean_status == "cleaned":
            extra = {"cleaned_at": timeutil.format_datetime(when)}
            if actual is not None:
                extra["actual_minutes"] = actual
        if failed:
            extra = {
                "cleaned_at": None,
                "inspection_attempts": int(str(task["inspection_attempts"])) + 1,
            }
        if clean_status == "inspected":
            extra = {
                "inspected_at": timeutil.format_datetime(when),
                "inspection_attempts": int(str(task["inspection_attempts"])) + 1,
            }
        if assigned_to is not None and assigned_to.strip():
            extra["assigned_to"] = dc.clean_name(assigned_to, "assigned_to")
        records.audited_update(
            store,
            actor,
            table="lodge_housekeeping_tasks",
            entity="lodge_housekeeping_task",
            record=task,
            updates={**extra, "status": clean_status, "status_reason": clean_reason},
            detail={
                "code": code,
                "from": task["status"],
                "to": clean_status,
                "reason": clean_reason,
                "room": task["room_code"],
            },
            action="status",
        )
        room_ready = False
        if clean_status == "inspected":
            room = get_room(store.conn, str(task["room_code"]))
            if room["status"] == "dirty":
                move_status(
                    store,
                    actor,
                    "room",
                    room,
                    "ready",
                    f"inspected clean by task {code}",
                )
                room_ready = True
    view = get_task(store.conn, code)
    view["room_ready"] = room_ready or view["room_status"] == "ready"
    view["inspection_failed"] = failed
    return view
