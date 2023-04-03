"""Housekeeping tasks: turnover, stayover, deep clean, turndown.

A task is worked ``pending -> in_progress -> cleaned`` and
then inspected: a pass (``inspected``) is the only thing that
can earn a dirty room its ``ready`` status, and a failure
returns the task to ``pending`` with the reason stated and
the attempt counted. One live task per room and kind keeps
the board honest; check-out raises its turnover task in the
same transaction that dirties the room.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation
from ridgeward.dining_common import (
    clean_name,
    clean_notes,
    mapped_getter,
    moment,
    require_reason,
)
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.lodge_common import (
    move_status,
    register,
)
from ridgeward.lodge_reservations import get_reservation
from ridgeward.lodge_rooms import get_room
from ridgeward.store import Store
from ridgeward.vocab_lodge import (
    HOUSEKEEPING_KINDS,
    HOUSEKEEPING_LIVE_STATUSES,
    HOUSEKEEPING_PRIORITIES,
    HOUSEKEEPING_STATUSES,
    HOUSEKEEPING_TRANSITIONS,
    MAX_ACTUAL_MINUTES,
    MAX_ESTIMATED_MINUTES,
    TURNOVER_ESTIMATED_MINUTES,
)

_TASK_SELECT = (
    "SELECT h.*, r.code AS room_code, r.status AS room_status, "
    "v.code AS reservation_code FROM lodge_housekeeping_tasks h "
    "JOIN lodge_rooms r ON r.id = h.room_id "
    "LEFT JOIN lodge_reservations v ON v.id = h.reservation_id "
)
_TASK_FIELDS_TEXT = (
    "id code room_code room_status reservation_code kind priority status "
    "status_reason assigned_to due_on estimated_minutes actual_minutes "
    "inspection_attempts cleaned_at inspected_at notes"
)
_TASK_FIELDS = tuple(_TASK_FIELDS_TEXT.split())
get_task = mapped_getter(
    _TASK_SELECT + "WHERE h.code = ?",
    "lodge housekeeping task",
    "housekeeping_not_found",
    lambda row: records.row_dict(row, _TASK_FIELDS),
)


def _require_no_live_task(
    conn: sqlite3.Connection, room_pk: int, room_code: str, kind: str
) -> None:
    live = ", ".join(f"'{status}'" for status in HOUSEKEEPING_LIVE_STATUSES)
    clash = conn.execute(
        f"SELECT code, status FROM lodge_housekeeping_tasks WHERE room_id = ? "
        f"AND kind = ? AND status IN ({live}) ORDER BY id",
        (room_pk, kind),
    ).fetchone()
    if clash is not None:
        raise ConflictError(
            f"room {room_code} already has live {kind} task {clash['code']} ({clash['status']})",
            code="housekeeping_task_open",
        )


def create_task(
    store: Store,
    actor: str,
    *,
    code: str,
    room_code: str,
    kind: str,
    due_on: str | None = None,
    priority: str = "normal",
    assigned_to: str = "",
    estimated_minutes: int = 30,
    reservation_code: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "housekeeping code")
    clean_kind = validation.require_choice(kind, "kind", HOUSEKEEPING_KINDS)
    clean_priority = validation.require_choice(priority, "priority", HOUSEKEEPING_PRIORITIES)
    estimate = validation.require_int(
        estimated_minutes, "estimated_minutes", minimum=1, maximum=MAX_ESTIMATED_MINUTES
    )
    due = timeutil.parse_date(due_on, "due_on") if due_on else timeutil.today_utc()
    assignee = clean_name(assigned_to, "assigned_to") if assigned_to.strip() else ""
    with store.write_transaction():
        room = get_room(store.conn, room_code)
        if room["status"] == "retired":
            raise ConflictError(
                f"room {room_code} is retired and takes no housekeeping",
                code="room_retired",
            )
        if clean_kind in ("stayover", "turndown") and room["status"] != "occupied":
            raise ConflictError(
                f"a {clean_kind} task needs an occupied room; {room_code} is {room['status']}",
                code="room_not_occupied",
            )
        reservation = get_reservation(store.conn, reservation_code) if reservation_code else None
        _require_no_live_task(store.conn, records.record_id(room), room_code, clean_kind)
        register(
            store,
            actor,
            "housekeeping",
            clean_code,
            sql=(
                "INSERT INTO lodge_housekeeping_tasks(code, room_id, reservation_id, "
                "kind, priority, status, assigned_to, due_on, estimated_minutes, "
                "notes, created_at, updated_at) VALUES "
                "(?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?)"
            ),
            values=(
                clean_code,
                records.record_id(room),
                records.record_id(reservation) if reservation else None,
                clean_kind,
                clean_priority,
                assignee,
                timeutil.format_date(due),
                estimate,
                clean_notes(notes),
            ),
        )
    return get_task(store.conn, clean_code)


def list_tasks(
    conn: sqlite3.Connection,
    *,
    room_code: str | None = None,
    kind: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    assigned_to: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    overdue_only: bool = False,
    as_of: str | None = None,
) -> list[dict[str, object]]:
    room_pk = records.record_id(get_room(conn, room_code)) if room_code else None
    first = timeutil.parse_date(from_on, "from_on") if from_on else None
    last = timeutil.parse_date(to_on, "to_on") if to_on else None
    if first is not None and last is not None and last < first:
        raise ValidationError("to_on must not be before from_on", code="invalid_interval")
    day = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    live = ", ".join(f"'{item}'" for item in HOUSEKEEPING_LIVE_STATUSES)
    rows = conn.execute(
        _TASK_SELECT + "WHERE (? IS NULL OR h.room_id = ?) AND (? IS NULL OR h.kind = ?) "
        "AND (? IS NULL OR h.status = ?) AND (? IS NULL OR h.priority = ?) "
        "AND (? IS NULL OR h.assigned_to = ?) "
        "AND (? IS NULL OR h.due_on >= ?) AND (? IS NULL OR h.due_on <= ?) "
        f"AND (? = 0 OR (h.due_on < ? AND h.status IN ({live}))) "
        "ORDER BY h.due_on, h.code",
        (
            room_pk,
            room_pk,
            validation.optional_choice(kind, "kind", HOUSEKEEPING_KINDS),
            validation.optional_choice(kind, "kind", HOUSEKEEPING_KINDS),
            validation.optional_choice(status, "status", HOUSEKEEPING_STATUSES),
            validation.optional_choice(status, "status", HOUSEKEEPING_STATUSES),
            validation.optional_choice(priority, "priority", HOUSEKEEPING_PRIORITIES),
            validation.optional_choice(priority, "priority", HOUSEKEEPING_PRIORITIES),
            assigned_to.strip() if assigned_to and assigned_to.strip() else None,
            assigned_to.strip() if assigned_to and assigned_to.strip() else None,
            timeutil.format_date(first) if first else None,
            timeutil.format_date(first) if first else None,
            timeutil.format_date(last) if last else None,
            timeutil.format_date(last) if last else None,
            1 if overdue_only else 0,
            timeutil.format_date(day),
        ),
    ).fetchall()
    tasks = []
    for row in rows:
        task = records.row_dict(row, _TASK_FIELDS)
        due = timeutil.parse_stored_date(str(task["due_on"]))
        task["overdue_days"] = (
            max(0, (day - due).days) if task["status"] in HOUSEKEEPING_LIVE_STATUSES else 0
        )
        tasks.append(task)
    return tasks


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
        sql=(
            "INSERT INTO lodge_housekeeping_tasks(code, room_id, reservation_id, "
            "kind, priority, status, assigned_to, due_on, estimated_minutes, "
            "notes, created_at, updated_at) VALUES "
            "(?, ?, ?, 'turnover', 'high', 'pending', '', ?, ?, '', ?, ?)"
        ),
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
    when = moment(at, "at")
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
            require_reason(reason, "fail a housekeeping inspection")
            if failed
            else require_reason(reason, "cancel a housekeeping task")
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
            extra["assigned_to"] = clean_name(assigned_to, "assigned_to")
        assignments = "".join(f"{field} = ?, " for field in extra)
        store.execute_audited(
            actor,
            "status",
            "lodge_housekeeping_task",
            records.record_id(task),
            f"UPDATE lodge_housekeeping_tasks SET {assignments}status = ?, "
            "status_reason = ?, updated_at = ? WHERE id = ?",
            (*extra.values(), clean_status, clean_reason, timeutil.now_stamp(), task["id"]),
            {
                "code": code,
                "from": task["status"],
                "to": clean_status,
                "reason": clean_reason,
                "room": task["room_code"],
            },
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
