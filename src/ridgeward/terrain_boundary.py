"""Ski-area boundary segments, their checks, and repair tasks.

A segment's status is earned, not declared: a failed check drops it to
needs_repair, a passing check returns it to ok and pushes the next due
date out by its interval, and the manual status command only closes a
segment or reopens a closed one into needs_repair. An open critical
repair holds a needs_repair segment down even when a check passes, and
a repair can only complete once the segment's latest check is a pass
recorded on or after the day the repair opened.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from ridgeward import members, records, terrain_common, timeutil, validation, vocab_terrain, zones
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_SEGMENT_SELECT = (
    "SELECT s.*, z.code AS zone_code, "
    "(SELECT COUNT(*) FROM boundary_repairs r WHERE r.segment_id = s.id "
    "AND r.status IN ('open', 'in_progress')) AS open_repairs, "
    "(SELECT COUNT(*) FROM boundary_repairs r WHERE r.segment_id = s.id "
    "AND r.status IN ('open', 'in_progress') AND r.priority = 'critical') "
    "AS open_critical_repairs, "
    "(SELECT COUNT(*) FROM boundary_checks c WHERE c.segment_id = s.id) AS checks_total, "
    "(SELECT COUNT(*) FROM boundary_checks c WHERE c.segment_id = s.id "
    "AND c.result = 'fail') AS checks_failed, "
    "(SELECT c.result FROM boundary_checks c WHERE c.segment_id = s.id "
    "ORDER BY c.checked_at DESC, c.id DESC LIMIT 1) AS last_check_result "
    "FROM boundary_segments s JOIN zones z ON z.id = s.zone_id "
)
_SEGMENT_FIELDS_TEXT = (
    "id code zone_code name kind length_m status check_interval_days "
    "installed_on last_checked_on next_due_on open_repairs "
    "open_critical_repairs checks_total checks_failed "
    "last_check_result notes"
)
_SEGMENT_FIELDS: tuple[str, ...] = tuple(_SEGMENT_FIELDS_TEXT.split())
_CHECK_SELECT = (
    "SELECT c.*, s.code AS segment_code, m.code AS member_code FROM boundary_checks c "
    "JOIN boundary_segments s ON s.id = c.segment_id "
    "JOIN members m ON m.id = c.member_id "
)
_CHECK_FIELDS_TEXT = "id segment_code member_code checked_at result condition_notes"
_CHECK_FIELDS: tuple[str, ...] = tuple(_CHECK_FIELDS_TEXT.split())


def _segment_dict(row: sqlite3.Row, as_of: date) -> dict[str, object]:
    segment = records.row_dict(row, _SEGMENT_FIELDS)
    late = terrain_common.overdue_days(str(segment["next_due_on"]), as_of)
    segment["check_overdue"] = late > 0 and segment["status"] != "closed"
    segment["overdue_days"] = late if segment["check_overdue"] else 0
    return segment


def get_segment(
    conn: sqlite3.Connection, code: str, *, as_of: str | None = None
) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _SEGMENT_SELECT + "WHERE s.code = ?", code, "segment", "segment_not_found"
    )
    return _segment_dict(row, terrain_common.as_of_date(as_of))


def _today() -> date:
    return timeutil.today_utc()


def create_segment(
    store: Store,
    actor: str,
    *,
    code: str,
    length_m: int,
    kind: str,
    name: str,
    zone_code: str,
    check_interval_days: int = vocab_terrain.DEFAULT_CHECK_INTERVAL_DAYS,
    installed_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "segment code")
    clean_name = validation.require_text(name, "name", max_length=160)
    clean_kind = validation.require_choice(kind, "kind", vocab_terrain.SEGMENT_KINDS)
    length = validation.require_int(
        length_m, "length_m", minimum=1, maximum=vocab_terrain.MAX_SEGMENT_LENGTH_M
    )
    interval = validation.require_int(
        check_interval_days,
        "check_interval_days",
        minimum=1,
        maximum=vocab_terrain.MAX_CHECK_INTERVAL_DAYS,
    )
    installed = terrain_common.past_date(installed_on, "installed_on")
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code)
        records.ensure_code_available(
            store.conn, "boundary_segments", clean_code, "segment", "duplicate_segment_code"
        )
        store.insert_audited(
            actor,
            "create",
            "boundary_segment",
            "INSERT INTO boundary_segments(code, zone_id, name, kind, length_m, status, "
            "check_interval_days, installed_on, next_due_on, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, 'ok', ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                zone_pk,
                clean_name,
                clean_kind,
                length,
                interval,
                timeutil.format_date(installed),
                timeutil.format_date(installed + timedelta(days=interval)),
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "zone": zone_code, "kind": clean_kind},
        )
    return get_segment(store.conn, clean_code)


def list_segments(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    kind: str | None = None,
    zone_code: str | None = None,
    overdue_only: bool = False,
    as_of: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab_terrain.SEGMENT_STATUSES)
    clean_kind = validation.optional_choice(kind, "kind", vocab_terrain.SEGMENT_KINDS)
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    when = terrain_common.as_of_date(as_of)
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _SEGMENT_SELECT + "WHERE (? IS NULL OR s.status = ?) AND (? IS NULL OR s.kind = ?) "
        "AND (? IS NULL OR s.zone_id = ?) "
        "AND (? IS NULL OR s.code LIKE ? ESCAPE '\\' OR s.name LIKE ? ESCAPE '\\') "
        "ORDER BY s.code",
        (clean_status,) * 2 + (clean_kind,) * 2 + (zone_pk,) * 2 + (pattern,) * 3,
    ).fetchall()
    found = [_segment_dict(row, when) for row in rows]
    return [s for s in found if s["check_overdue"]] if overdue_only else found


def update_segment(
    store: Store,
    actor: str,
    code: str,
    *,
    name: str | None = None,
    length_m: int | None = None,
    check_interval_days: int | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Correct segment facts; a shorter interval pulls the due date in."""
    updates: dict[str, object] = {}
    if name is not None:
        updates["name"] = validation.require_text(name, "name", max_length=160)
    if length_m is not None:
        updates["length_m"] = validation.require_int(
            length_m, "length_m", minimum=1, maximum=vocab_terrain.MAX_SEGMENT_LENGTH_M
        )
    if check_interval_days is not None:
        updates["check_interval_days"] = validation.require_int(
            check_interval_days,
            "check_interval_days",
            minimum=1,
            maximum=vocab_terrain.MAX_CHECK_INTERVAL_DAYS,
        )
    if notes is not None:
        updates["notes"] = validation.optional_text(notes, "notes")
    with store.write_transaction():
        segment = get_segment(store.conn, code)
        if "check_interval_days" in updates and segment["last_checked_on"]:
            base = timeutil.parse_stored_date(str(segment["last_checked_on"]))
            due = base + timedelta(days=int(str(updates["check_interval_days"])))
            updates["next_due_on"] = timeutil.format_date(due)
        terrain_common.apply_updates(
            store,
            actor,
            table="boundary_segments",
            entity="boundary_segment",
            record=segment,
            updates=updates,
        )
    return get_segment(store.conn, code)


def set_segment_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab_terrain.SEGMENT_STATUSES)
    with store.write_transaction():
        segment = get_segment(store.conn, code)
        records.require_transition(
            vocab_terrain.SEGMENT_TRANSITIONS,
            str(segment["status"]),
            clean_status,
            "segment",
            str(segment["code"]),
        )
        # Reopening a closed segment makes its check due immediately:
        # nobody has verified the line while it was out of service.
        due = (
            timeutil.format_date(_today())
            if clean_status == "needs_repair"
            else segment["next_due_on"]
        )
        store.conn.execute(
            "UPDATE boundary_segments SET status = ?, next_due_on = ?, updated_at = ? WHERE id = ?",
            (clean_status, due, timeutil.now_stamp(), segment["id"]),
        )
        store.audit(
            actor,
            "status",
            "boundary_segment",
            records.record_id(segment),
            {"code": segment["code"], "from": segment["status"], "to": clean_status},
        )
    return get_segment(store.conn, code)


def latest_check(conn: sqlite3.Connection, segment_id: int) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM boundary_checks WHERE segment_id = ? "
        "ORDER BY checked_at DESC, id DESC LIMIT 1",
        (segment_id,),
    ).fetchone()
    return row


def record_check(
    store: Store,
    actor: str,
    *,
    segment_code: str,
    member_code: str,
    result: str,
    checked_at: str | None = None,
    condition_notes: str = "",
) -> dict[str, object]:
    clean_result = validation.require_choice(result, "result", vocab_terrain.CHECK_RESULTS)
    when = terrain_common.event_datetime(checked_at, "checked_at")
    clean_notes = validation.optional_text(condition_notes, "condition_notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        segment = get_segment(store.conn, segment_code)
        if segment["status"] == "closed":
            raise ConflictError(
                f"segment {segment['code']} is closed and cannot be checked",
                code="segment_closed",
            )
        member_pk = members.active_member_id(store.conn, member_code, "checker")
        if when.date() < timeutil.parse_stored_date(str(segment["installed_on"])):
            raise ValidationError(
                f"checked_at {timeutil.format_datetime(when)} is before installation "
                f"{segment['installed_on']}",
                code="check_before_install",
            )
        latest = latest_check(store.conn, records.record_id(segment))
        if latest is not None and timeutil.format_datetime(when) < str(latest["checked_at"]):
            raise ConflictError(
                f"check at {timeutil.format_datetime(when)} predates the latest check "
                f"at {latest['checked_at']} for segment {segment['code']}",
                code="check_out_of_order",
            )
        check_id = store.insert_audited(
            actor,
            "record",
            "boundary_check",
            "INSERT INTO boundary_checks(segment_id, member_id, checked_at, result, "
            "condition_notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                segment["id"],
                member_pk,
                timeutil.format_datetime(when),
                clean_result,
                clean_notes,
                stamp,
                stamp,
            ),
            {"segment": segment["code"], "result": clean_result},
        )
        held = clean_result == "pass" and int(str(segment["open_critical_repairs"])) > 0
        if clean_result == "fail" or (held and segment["status"] == "needs_repair"):
            new_status = "needs_repair"
        else:
            new_status = "ok"
            held = False
        interval = int(str(segment["check_interval_days"]))
        store.conn.execute(
            "UPDATE boundary_segments SET status = ?, last_checked_on = ?, "
            "next_due_on = ?, updated_at = ? WHERE id = ?",
            (
                new_status,
                timeutil.format_date(when.date()),
                timeutil.format_date(when.date() + timedelta(days=interval)),
                stamp,
                segment["id"],
            ),
        )
        row = store.conn.execute(_CHECK_SELECT + "WHERE c.id = ?", (check_id,)).fetchone()
    check = records.row_dict(row, _CHECK_FIELDS)
    check["segment_status"] = new_status
    check["held_by_critical_repair"] = held
    return check


def list_checks(conn: sqlite3.Connection, segment_code: str) -> list[dict[str, object]]:
    segment = get_segment(conn, segment_code)
    return records.list_rows(
        conn,
        _CHECK_SELECT + "WHERE c.segment_id = ? ORDER BY c.checked_at, c.id",
        (segment["id"],),
        _CHECK_FIELDS,
    )


def overdue_checks(
    conn: sqlite3.Connection, *, as_of: str | None = None
) -> list[dict[str, object]]:
    when = terrain_common.as_of_date(as_of)
    rows = conn.execute(
        _SEGMENT_SELECT
        + "WHERE s.status != 'closed' AND s.next_due_on < ? ORDER BY s.next_due_on, s.code",
        (timeutil.format_date(when),),
    ).fetchall()
    return [_segment_dict(row, when) for row in rows]
