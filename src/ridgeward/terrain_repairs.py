"""Boundary repair tasks: assignment, priority, recheck-gated completion.

A repair completes only when its segment's latest check is a pass
recorded on or after the day the repair opened, so closing the ticket
always trails a verified line rather than preceding one.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import (
    members,
    records,
    terrain_boundary,
    terrain_common,
    timeutil,
    validation,
    vocab_terrain,
)
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_REPAIR_SELECT = (
    "SELECT r.*, s.code AS segment_code, z.code AS zone_code, "
    "m.code AS assigned_member_code FROM boundary_repairs r "
    "JOIN boundary_segments s ON s.id = r.segment_id "
    "JOIN zones z ON z.id = s.zone_id "
    "LEFT JOIN members m ON m.id = r.assigned_member_id "
)
_REPAIR_FIELDS_TEXT = (
    "id code segment_code zone_code title assigned_member_code priority "
    "opened_on due_on status completed_on notes"
)
_REPAIR_FIELDS: tuple[str, ...] = tuple(_REPAIR_FIELDS_TEXT.split())


def _repair_dict(row: sqlite3.Row, as_of: date) -> dict[str, object]:
    repair = records.row_dict(row, _REPAIR_FIELDS)
    due = repair["due_on"]
    late = terrain_common.overdue_days(str(due), as_of) if due else 0
    repair["overdue"] = late > 0 and repair["status"] in vocab_terrain.REPAIR_OPEN_STATUSES
    repair["overdue_days"] = late if repair["overdue"] else 0
    return repair


def get_repair(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _REPAIR_SELECT + "WHERE r.code = ?", code, "repair", "repair_not_found"
    )
    return _repair_dict(row, timeutil.today_utc())


def create_repair(
    store: Store,
    actor: str,
    *,
    code: str,
    segment_code: str,
    title: str,
    assigned_member_code: str | None = None,
    priority: str = "normal",
    opened_on: str | None = None,
    due_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "repair code")
    clean_title = validation.require_text(title, "title", max_length=200)
    clean_priority = validation.require_choice(
        priority, "priority", vocab_terrain.REPAIR_PRIORITIES
    )
    opened = terrain_common.past_date(opened_on, "opened_on")
    due = timeutil.parse_date(due_on, "due_on") if due_on else None
    if due is not None and due < opened:
        raise ValidationError(
            f"due_on {timeutil.format_date(due)} is before opened_on "
            f"{timeutil.format_date(opened)}",
            code="due_before_opened",
        )
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        segment = terrain_boundary.get_segment(store.conn, segment_code)
        if segment["status"] == "closed":
            raise ConflictError(
                f"segment {segment['code']} is closed; reopen it before raising repairs",
                code="segment_closed",
            )
        assignee_pk = (
            terrain_common.active_member_id(store.conn, assigned_member_code, "assignee")
            if assigned_member_code
            else None
        )
        records.ensure_code_available(
            store.conn, "boundary_repairs", clean_code, "repair", "duplicate_repair_code"
        )
        store.insert_audited(
            actor,
            "create",
            "boundary_repair",
            "INSERT INTO boundary_repairs(code, segment_id, title, assigned_member_id, "
            "priority, opened_on, due_on, status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, ?)",
            (
                clean_code,
                segment["id"],
                clean_title,
                assignee_pk,
                clean_priority,
                timeutil.format_date(opened),
                timeutil.format_date(due) if due else None,
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "segment": segment["code"], "priority": clean_priority},
        )
    return get_repair(store.conn, clean_code)


def list_repairs(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    priority: str | None = None,
    segment_code: str | None = None,
    assigned_member_code: str | None = None,
    overdue_only: bool = False,
    as_of: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab_terrain.REPAIR_STATUSES)
    clean_priority = validation.optional_choice(
        priority, "priority", vocab_terrain.REPAIR_PRIORITIES
    )
    segment_pk = (
        records.record_id(terrain_boundary.get_segment(conn, segment_code))
        if segment_code
        else None
    )
    assignee_pk = members.member_id(conn, assigned_member_code) if assigned_member_code else None
    when = terrain_common.as_of_date(as_of)
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _REPAIR_SELECT + "WHERE (? IS NULL OR r.status = ?) AND (? IS NULL OR r.priority = ?) "
        "AND (? IS NULL OR r.segment_id = ?) AND (? IS NULL OR r.assigned_member_id = ?) "
        "AND (? IS NULL OR r.code LIKE ? ESCAPE '\\' OR r.title LIKE ? ESCAPE '\\') "
        "ORDER BY CASE r.priority WHEN 'critical' THEN 0 WHEN 'high' THEN 1 "
        "WHEN 'normal' THEN 2 ELSE 3 END, r.due_on IS NULL, r.due_on, r.code",
        (
            clean_status,
            clean_status,
            clean_priority,
            clean_priority,
            segment_pk,
            segment_pk,
            assignee_pk,
            assignee_pk,
            pattern,
            pattern,
            pattern,
        ),
    ).fetchall()
    found = [_repair_dict(row, when) for row in rows]
    return [r for r in found if r["overdue"]] if overdue_only else found


def advance_repair(
    store: Store, actor: str, code: str, status: str, *, on: str | None = None
) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab_terrain.REPAIR_STATUSES)
    when = terrain_common.past_date(on, "on")
    with store.write_transaction():
        repair = get_repair(store.conn, code)
        records.require_transition(
            vocab_terrain.REPAIR_TRANSITIONS,
            str(repair["status"]),
            clean_status,
            "repair",
            str(repair["code"]),
        )
        if when < timeutil.parse_stored_date(str(repair["opened_on"])):
            raise ValidationError(
                f"on {timeutil.format_date(when)} is before opened_on {repair['opened_on']}",
                code="date_before_opened",
            )
        if clean_status == "done":
            segment = terrain_boundary.get_segment(store.conn, str(repair["segment_code"]))
            latest = terrain_boundary.latest_check(store.conn, records.record_id(segment))
            rechecked = (
                latest is not None
                and latest["result"] == "pass"
                and str(latest["checked_at"])[:10] >= str(repair["opened_on"])
            )
            if not rechecked:
                raise ConflictError(
                    f"repair {repair['code']} cannot complete: segment "
                    f"{segment['code']} has no passing check on or after "
                    f"{repair['opened_on']}",
                    code="repair_recheck_required",
                )
        store.conn.execute(
            "UPDATE boundary_repairs SET status = ?, completed_on = ?, updated_at = ? WHERE id = ?",
            (
                clean_status,
                timeutil.format_date(when) if clean_status == "done" else None,
                timeutil.now_stamp(),
                repair["id"],
            ),
        )
        store.audit(
            actor,
            "advance",
            "boundary_repair",
            records.record_id(repair),
            {"code": repair["code"], "from": repair["status"], "to": clean_status},
        )
    return get_repair(store.conn, code)


def assign_repair(
    store: Store, actor: str, code: str, *, assigned_member_code: str
) -> dict[str, object]:
    """Hand an open repair to an active member; finished work stays put."""
    with store.write_transaction():
        repair = get_repair(store.conn, code)
        if repair["status"] not in vocab_terrain.REPAIR_OPEN_STATUSES:
            raise ConflictError(
                f"repair {repair['code']} is {repair['status']} and cannot be assigned",
                code="repair_not_open",
            )
        assignee_pk = terrain_common.active_member_id(store.conn, assigned_member_code, "assignee")
        if repair["assigned_member_code"] == assigned_member_code.upper():
            raise ValidationError(
                f"repair {repair['code']} is already assigned to {repair['assigned_member_code']}",
                code="no_changes",
            )
        store.conn.execute(
            "UPDATE boundary_repairs SET assigned_member_id = ?, updated_at = ? WHERE id = ?",
            (assignee_pk, timeutil.now_stamp(), repair["id"]),
        )
        store.audit(
            actor,
            "assign",
            "boundary_repair",
            records.record_id(repair),
            {"code": repair["code"], "assigned": assigned_member_code.upper()},
        )
    return get_repair(store.conn, code)
