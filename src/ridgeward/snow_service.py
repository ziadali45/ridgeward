"""Gun service tasks and the critical-work hold on a gun.

Raising a critical task on a ready gun drops it to maintenance at
once; a running gun finishes its run first and then drops. The gun
returns to ready only when the last open critical task closes, and
the manual gun-status command refuses to shortcut that hold.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import (
    members,
    records,
    snow_guns,
    snowmaking_common,
    timeutil,
    validation,
    vocab_snowmaking,
)
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_SERVICE_SELECT = (
    "SELECT t.*, g.code AS gun_code, z.code AS zone_code, "
    "m.code AS assigned_member_code FROM snow_service_tasks t "
    "JOIN snow_guns g ON g.id = t.gun_id JOIN zones z ON z.id = g.zone_id "
    "LEFT JOIN members m ON m.id = t.assigned_member_id "
)
_SERVICE_FIELDS_TEXT = (
    "id code gun_code zone_code title priority status assigned_member_code "
    "opened_on due_on completed_on notes"
)
_SERVICE_FIELDS: tuple[str, ...] = tuple(_SERVICE_FIELDS_TEXT.split())
_PRIORITY_ORDER = (
    "CASE t.priority WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'normal' THEN 2 ELSE 3 END"
)


def _service_dict(row: sqlite3.Row, as_of: date) -> dict[str, object]:
    task = records.row_dict(row, _SERVICE_FIELDS)
    late = snowmaking_common.overdue_days(str(task["due_on"]), as_of)
    task["overdue"] = late > 0 and task["status"] in vocab_snowmaking.SERVICE_OPEN_STATUSES
    task["overdue_days"] = late if task["overdue"] else 0
    return task


def get_service(
    conn: sqlite3.Connection, code: str, *, as_of: str | None = None
) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _SERVICE_SELECT + "WHERE t.code = ?", code, "service task", "service_not_found"
    )
    return _service_dict(row, snowmaking_common.as_of_date(as_of))


def create_service(
    store: Store,
    actor: str,
    *,
    code: str,
    gun_code: str,
    title: str,
    due_on: str,
    priority: str = "normal",
    assigned_member_code: str | None = None,
    opened_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "service code")
    clean_title = validation.require_text(title, "title", max_length=200)
    clean_priority = validation.require_choice(
        priority, "priority", vocab_snowmaking.SERVICE_PRIORITIES
    )
    due = timeutil.parse_date(due_on, "due_on") if due_on else None
    if due is None:
        raise ValidationError("due_on is required", code="missing_field")
    # An omitted opened_on means today, but never after the due date:
    # raising an already-overdue task must not refuse itself.
    opened = (
        snowmaking_common.past_date(opened_on, "opened_on")
        if opened_on
        else min(timeutil.today_utc(), due)
    )
    if due < opened:
        raise ValidationError(
            f"due_on {timeutil.format_date(due)} is before opened_on "
            f"{timeutil.format_date(opened)}",
            code="due_before_opened",
        )
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        gun = snow_guns.get_gun(store.conn, gun_code)
        if gun["status"] == "retired":
            raise ConflictError(
                f"snow gun {gun['code']} is retired and takes no service tasks",
                code="gun_retired",
            )
        assigned_pk = (
            members.active_member_id(store.conn, assigned_member_code, "assignee")
            if assigned_member_code
            else None
        )
        records.ensure_code_available(
            store.conn, "snow_service_tasks", clean_code, "service task", "duplicate_service_code"
        )
        store.insert_audited(
            actor,
            "create",
            "snow_service_task",
            "INSERT INTO snow_service_tasks(code, gun_id, title, priority, status, "
            "assigned_member_id, opened_on, due_on, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                gun["id"],
                clean_title,
                clean_priority,
                assigned_pk,
                timeutil.format_date(opened),
                timeutil.format_date(due),
                validation.optional_text(notes, "notes"),
                stamp,
                stamp,
            ),
            {"code": clean_code, "gun": gun["code"], "priority": clean_priority},
        )
        gun_status = str(gun["status"])
        if clean_priority == "critical" and gun_status == "ready":
            store.conn.execute(
                "UPDATE snow_guns SET status = 'maintenance', updated_at = ? WHERE id = ?",
                (stamp, gun["id"]),
            )
            gun_status = "maintenance"
    task = get_service(store.conn, clean_code)
    task["gun_status"] = gun_status
    return task


def list_service(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    priority: str | None = None,
    gun_code: str | None = None,
    assigned_member_code: str | None = None,
    overdue_only: bool = False,
    as_of: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab_snowmaking.SERVICE_STATUSES)
    clean_priority = validation.optional_choice(
        priority, "priority", vocab_snowmaking.SERVICE_PRIORITIES
    )
    gun_pk = records.record_id(snow_guns.get_gun(conn, gun_code)) if gun_code else None
    when = snowmaking_common.as_of_date(as_of)
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _SERVICE_SELECT + "WHERE (? IS NULL OR t.status = ?) AND (? IS NULL OR t.priority = ?) "
        "AND (? IS NULL OR t.gun_id = ?) AND (? IS NULL OR m.code = ?) "
        "AND (? IS NULL OR t.code LIKE ? ESCAPE '\\' OR t.title LIKE ? ESCAPE '\\') "
        f"ORDER BY {_PRIORITY_ORDER}, t.due_on, t.code",
        (clean_status,) * 2
        + (clean_priority,) * 2
        + (gun_pk,) * 2
        + (assigned_member_code.upper() if assigned_member_code else None,) * 2
        + (pattern,) * 3,
    ).fetchall()
    found = [_service_dict(row, when) for row in rows]
    return [task for task in found if task["overdue"]] if overdue_only else found


def overdue_service(
    conn: sqlite3.Connection, *, as_of: str | None = None
) -> list[dict[str, object]]:
    return list_service(conn, overdue_only=True, as_of=as_of)


def advance_service(
    store: Store, actor: str, code: str, status: str, *, on: str | None = None
) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab_snowmaking.SERVICE_STATUSES)
    with store.write_transaction():
        task = get_service(store.conn, code)
        records.require_transition(
            vocab_snowmaking.SERVICE_TRANSITIONS,
            str(task["status"]),
            clean_status,
            "service task",
            str(task["code"]),
        )
        completed_on: str | None = None
        if clean_status == "done":
            done_day = snowmaking_common.past_date(on, "on")
            if done_day < timeutil.parse_stored_date(str(task["opened_on"])):
                raise ValidationError(
                    f"on {timeutil.format_date(done_day)} is before the task opened "
                    f"{task['opened_on']}",
                    code="completed_before_opened",
                )
            completed_on = timeutil.format_date(done_day)
        store.conn.execute(
            "UPDATE snow_service_tasks SET status = ?, completed_on = ?, "
            "updated_at = ? WHERE id = ?",
            (clean_status, completed_on, timeutil.now_stamp(), task["id"]),
        )
        gun = snow_guns.get_gun(store.conn, str(task["gun_code"]))
        gun_status = str(gun["status"])
        held = False
        if clean_status in ("done", "cancelled") and gun_status == "maintenance":
            remaining = snow_guns.open_critical_count(store.conn, records.record_id(gun))
            held = remaining > 0
            if not held:
                store.conn.execute(
                    "UPDATE snow_guns SET status = 'ready', updated_at = ? WHERE id = ?",
                    (timeutil.now_stamp(), gun["id"]),
                )
                gun_status = "ready"
        store.audit(
            actor,
            "advance",
            "snow_service_task",
            records.record_id(task),
            {"code": task["code"], "from": task["status"], "to": clean_status},
        )
    advanced = get_service(store.conn, code)
    advanced["gun_status"] = gun_status
    advanced["held_by_critical_service"] = held
    return advanced
