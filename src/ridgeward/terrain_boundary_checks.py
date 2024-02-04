"""Boundary segment checks: recording, listing, and overdue checks.

A check is the evidence that moves a segment: a fail drops it to
needs_repair, a pass returns it to ok and pushes the next due date
out by its interval. Segment creation and status live in
terrain_boundary."""

from __future__ import annotations

from datetime import timedelta

from ridgeward import members, records, terrain_common, timeutil, validation, vocab_terrain
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.terrain_boundary import _SEGMENT_SELECT, _segment_dict, get_segment

_CHECK_SELECT = (
    "SELECT c.*, s.code AS segment_code, m.code AS member_code FROM boundary_checks c "
    "JOIN boundary_segments s ON s.id = c.segment_id "
    "JOIN members m ON m.id = c.member_id "
)

_CHECK_FIELDS_TEXT = "id segment_code member_code checked_at result condition_notes"

_CHECK_FIELDS: tuple[str, ...] = tuple(_CHECK_FIELDS_TEXT.split())


def latest_check(conn: records.Connection, segment_id: int) -> records.Row | None:
    row: records.Row | None = conn.execute(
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


def list_checks(conn: records.Connection, segment_code: str) -> list[dict[str, object]]:
    segment = get_segment(conn, segment_code)
    return records.list_rows(
        conn,
        _CHECK_SELECT + "WHERE c.segment_id = ? ORDER BY c.checked_at, c.id",
        (segment["id"],),
        _CHECK_FIELDS,
    )


def overdue_checks(
    conn: records.Connection, *, as_of: str | None = None
) -> list[dict[str, object]]:
    when = terrain_common.as_of_date(as_of)
    rows = conn.execute(
        _SEGMENT_SELECT
        + "WHERE s.status != 'closed' AND s.next_due_on < ? ORDER BY s.next_due_on, s.code",
        (timeutil.format_date(when),),
    ).fetchall()
    return [_segment_dict(row, when) for row in rows]
