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

from datetime import date, timedelta

from ridgeward import records, terrain_common, timeutil, validation, vocab_terrain, zones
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


def _segment_dict(row: records.Row, as_of: date) -> dict[str, object]:
    segment = records.row_dict(row, _SEGMENT_FIELDS)
    late = terrain_common.overdue_days(str(segment["next_due_on"]), as_of)
    segment["check_overdue"] = late > 0 and segment["status"] != "closed"
    segment["overdue_days"] = late if segment["check_overdue"] else 0
    return segment


def get_segment(
    conn: records.Connection, code: str, *, as_of: str | None = None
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
    conn: records.Connection,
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
    updates = validation.collect_updates(
        ("name", name, validation.text("name")),
        (
            "length_m",
            length_m,
            validation.bounded("length_m", vocab_terrain.MAX_SEGMENT_LENGTH_M, 1),
        ),
        (
            "check_interval_days",
            check_interval_days,
            validation.bounded("check_interval_days", vocab_terrain.MAX_CHECK_INTERVAL_DAYS, 1),
        ),
        ("notes", notes, validation.optional("notes")),
    )
    with store.write_transaction():
        segment = get_segment(store.conn, code)
        if "check_interval_days" in updates and segment["last_checked_on"]:
            base = timeutil.parse_stored_date(str(segment["last_checked_on"]))
            due = base + timedelta(days=int(str(updates["check_interval_days"])))
            updates["next_due_on"] = timeutil.format_date(due)
        records.apply_updates(
            store, actor, "boundary_segments", "boundary_segment", segment, updates
        )
    return get_segment(store.conn, code)


def set_segment_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab_terrain.SEGMENT_STATUSES)
    with store.write_transaction():
        segment = get_segment(store.conn, code)
        records.require_transition(
            vocab_terrain.SEGMENT_TRANSITIONS, segment, clean_status, "segment"
        )
        # Reopening a closed segment makes its check due immediately:
        # nobody has verified the line while it was out of service.
        due = (
            timeutil.format_date(_today())
            if clean_status == "needs_repair"
            else segment["next_due_on"]
        )
        store.execute_audited(
            actor,
            "status",
            "boundary_segment",
            records.record_id(segment),
            "UPDATE boundary_segments SET status = ?, next_due_on = ?, updated_at = ? WHERE id = ?",
            (clean_status, due, timeutil.now_stamp(), segment["id"]),
            {"code": segment["code"], "from": segment["status"], "to": clean_status},
        )
    return get_segment(store.conn, code)
