"""Scheduling inputs: coverage requirements, availability, rest rules.

These are the planner's declared inputs. A requirement says which role a
zone needs, how many seats, on which days, and over what daily window.
Availability declarations refine a member's day: ``unavailable`` always
wins, a windowed ``available``/``preferred`` declaration only covers the
window it names, and no declaration at all means ordinarily available.
Rest rules are stored per role with a seeded global row as fallback.
"""

from __future__ import annotations

import sqlite3
from datetime import date, time

from ridgeward import members, records, timeutil, validation, vocab, zones
from ridgeward.errors import ConflictError, NotFoundError, ValidationError
from ridgeward.store import Store

REQUIREMENT_FIELDS = (
    "id",
    "code",
    "zone_code",
    "zone_id",
    "role",
    "min_count",
    "weekdays",
    "starts_on",
    "ends_on",
    "start_time",
    "end_time",
    "priority",
    "status",
    "notes",
)
AVAILABILITY_FIELDS = ("id", "member_code", "on_date", "kind", "start_time", "end_time", "notes")
_WEEKDAY_ALIASES = {
    "monday": "mon",
    "tuesday": "tue",
    "wednesday": "wed",
    "thursday": "thu",
    "friday": "fri",
    "saturday": "sat",
    "sunday": "sun",
}
_REQUIREMENT_SELECT = (
    "SELECT r.*, z.code AS zone_code FROM coverage_requirements r JOIN zones z ON z.id = r.zone_id "
)


def parse_weekdays(raw: str) -> tuple[str, ...]:
    """Canonical weekday codes in Monday-first order, duplicates refused."""
    parts = [part.strip().lower() for part in raw.split(",") if part.strip()]
    if not parts:
        raise ValidationError("weekdays must name at least one day", code="invalid_weekday")
    resolved: list[str] = []
    for part in parts:
        code = _WEEKDAY_ALIASES.get(part, part)
        if code not in vocab.WEEKDAY_CODES:
            raise ValidationError(
                f"weekday must be one of {', '.join(vocab.WEEKDAY_CODES)}, got {part!r}",
                code="invalid_weekday",
            )
        if code in resolved:
            raise ValidationError(f"weekday {code} is listed twice", code="invalid_weekday")
        resolved.append(code)
    return tuple(day for day in vocab.WEEKDAY_CODES if day in resolved)


def parse_clock(raw: str, field: str) -> time:
    """A strict HH:MM wall-clock time; seconds and 24:00 are refused."""
    text = raw.strip()
    pieces = text.split(":")
    if len(pieces) != 2 or len(pieces[0]) != 2 or len(pieces[1]) != 2:
        raise ValidationError(f"{field} must be HH:MM, got {raw!r}", code="invalid_time")
    if not (pieces[0].isdigit() and pieces[1].isdigit()):
        raise ValidationError(f"{field} must be HH:MM, got {raw!r}", code="invalid_time")
    hour, minute = int(pieces[0]), int(pieces[1])
    if hour > 23 or minute > 59:
        raise ValidationError(f"{field} must be HH:MM, got {raw!r}", code="invalid_time")
    return time(hour, minute)


def format_clock(value: time) -> str:
    return f"{value.hour:02d}:{value.minute:02d}"


def _window_minutes(start: time, end: time) -> int:
    return (end.hour * 60 + end.minute) - (start.hour * 60 + start.minute)


def _requirement_dict(row: sqlite3.Row) -> dict[str, object]:
    record = records.row_dict(row, REQUIREMENT_FIELDS)
    weekdays = str(record["weekdays"])
    record["weekdays"] = weekdays.split(",") if weekdays else []
    return record


def show_requirement(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    return _requirement_dict(
        records.fetch_by_code(
            conn,
            _REQUIREMENT_SELECT + "WHERE r.code = ?",
            code,
            "coverage requirement",
            "requirement_not_found",
        )
    )


def create_requirement(
    store: Store,
    actor: str,
    *,
    code: str,
    zone_code: str,
    role: str,
    min_count: int = 1,
    weekdays: str | None = None,
    starts_on: str | None = None,
    ends_on: str | None = None,
    start_time: str = "08:00",
    end_time: str = "16:00",
    priority: str = "normal",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "requirement code")
    clean_role = validation.require_choice(role, "role", vocab.SCHEDULE_ROLES)
    clean_count = validation.require_int(min_count, "min_count", minimum=1, maximum=50)
    clean_priority = validation.require_choice(priority, "priority", vocab.SCHEDULE_PRIORITIES)
    clean_notes = validation.optional_text(notes, "notes")
    starts_clock = parse_clock(start_time, "start_time")
    ends_clock = parse_clock(end_time, "end_time")
    if ends_clock <= starts_clock:
        raise ValidationError(
            "end_time must be after start_time", code="requirement_window_invalid"
        )
    if _window_minutes(starts_clock, ends_clock) > 16 * 60:
        raise ValidationError(
            "a requirement window may not exceed 16 hours", code="requirement_window_too_long"
        )
    if weekdays and (starts_on or ends_on):
        raise ValidationError(
            "give either --weekdays or --starts-on/--ends-on, not both",
            code="requirement_schedule_ambiguous",
        )
    if not weekdays and not (starts_on and ends_on):
        raise ValidationError(
            "a requirement needs --weekdays or both --starts-on and --ends-on",
            code="requirement_schedule_missing",
        )
    weekday_text = ",".join(parse_weekdays(weekdays)) if weekdays else ""
    range_start = timeutil.parse_date(starts_on, "starts_on") if starts_on else None
    range_end = timeutil.parse_date(ends_on, "ends_on") if ends_on else None
    if range_start is not None and range_end is not None and range_end < range_start:
        raise ValidationError("ends_on must not be before starts_on", code="date_range_invalid")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code)
        records.ensure_code_available(
            store.conn,
            "coverage_requirements",
            clean_code,
            label="coverage requirement",
            error_code="duplicate_requirement_code",
        )
        store.insert_audited(
            actor,
            "create",
            "coverage_requirement",
            "INSERT INTO coverage_requirements(code, zone_id, role, min_count, weekdays, "
            "starts_on, ends_on, start_time, end_time, priority, status, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)",
            (
                clean_code,
                zone_pk,
                clean_role,
                clean_count,
                weekday_text,
                timeutil.format_date(range_start) if range_start else None,
                timeutil.format_date(range_end) if range_end else None,
                format_clock(starts_clock),
                format_clock(ends_clock),
                clean_priority,
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "role": clean_role, "priority": clean_priority},
        )
    return show_requirement(store.conn, clean_code)


def list_requirements(
    conn: sqlite3.Connection,
    *,
    zone_code: str | None = None,
    role: str | None = None,
    status: str | None = None,
    priority: str | None = None,
) -> list[dict[str, object]]:
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    clean_role = validation.optional_choice(role, "role", vocab.SCHEDULE_ROLES)
    clean_status = validation.optional_choice(status, "status", vocab.REQUIREMENT_STATUSES)
    clean_priority = validation.optional_choice(priority, "priority", vocab.SCHEDULE_PRIORITIES)
    rows = conn.execute(
        _REQUIREMENT_SELECT + "WHERE (? IS NULL OR r.zone_id = ?) AND (? IS NULL OR r.role = ?) "
        "AND (? IS NULL OR r.status = ?) AND (? IS NULL OR r.priority = ?) "
        "ORDER BY r.code",
        (
            zone_pk,
            zone_pk,
            clean_role,
            clean_role,
            clean_status,
            clean_status,
            clean_priority,
            clean_priority,
        ),
    ).fetchall()
    return [_requirement_dict(row) for row in rows]


def set_requirement_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab.REQUIREMENT_STATUSES)
    with store.write_transaction():
        current = show_requirement(store.conn, code)
        if current["status"] == clean_status:
            raise ValidationError(
                f"requirement {current['code']} is already {clean_status}", code="no_changes"
            )
        store.conn.execute(
            "UPDATE coverage_requirements SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), current["id"]),
        )
        store.audit(
            actor,
            "status",
            "coverage_requirement",
            records.record_id(current),
            {"code": current["code"], "from": current["status"], "to": clean_status},
        )
    return show_requirement(store.conn, code)


def requirement_applies(record: dict[str, object], on_date: date) -> bool:
    """Whether a requirement row demands seats on ``on_date``."""
    weekdays = record["weekdays"]
    if isinstance(weekdays, list) and weekdays:
        return vocab.WEEKDAY_CODES[on_date.weekday()] in weekdays
    starts = record["starts_on"]
    ends = record["ends_on"]
    if isinstance(starts, str) and isinstance(ends, str):
        return starts <= timeutil.format_date(on_date) <= ends
    return False


def active_requirements(conn: sqlite3.Connection) -> list[dict[str, object]]:
    return list_requirements(conn, status="active")


def _availability_dict(row: sqlite3.Row) -> dict[str, object]:
    return records.row_dict(row, AVAILABILITY_FIELDS)


def _declaration_span(row: sqlite3.Row) -> tuple[int, int]:
    """Minute-of-day span of a declaration; no window means the whole day."""
    if row["start_time"] is None:
        return (0, 24 * 60)
    start = parse_clock(str(row["start_time"]), "start_time")
    end = parse_clock(str(row["end_time"]), "end_time")
    return (start.hour * 60 + start.minute, end.hour * 60 + end.minute)


def add_availability(
    store: Store,
    actor: str,
    *,
    member_code: str,
    on_date: str,
    kind: str,
    start_time: str | None = None,
    end_time: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_kind = validation.require_choice(kind, "kind", vocab.SCHEDULE_AVAILABILITY_KINDS)
    declared_on = timeutil.parse_date(on_date, "date")
    clean_notes = validation.optional_text(notes, "notes")
    if (start_time is None) != (end_time is None):
        raise ValidationError(
            "give both --start-time and --end-time, or neither",
            code="availability_window_incomplete",
        )
    window: tuple[int, int] | None = None
    stored_start: str | None = None
    stored_end: str | None = None
    if start_time is not None and end_time is not None:
        starts_clock = parse_clock(start_time, "start_time")
        ends_clock = parse_clock(end_time, "end_time")
        if ends_clock <= starts_clock:
            raise ValidationError(
                "end_time must be after start_time", code="availability_window_invalid"
            )
        window = (
            starts_clock.hour * 60 + starts_clock.minute,
            ends_clock.hour * 60 + ends_clock.minute,
        )
        stored_start = format_clock(starts_clock)
        stored_end = format_clock(ends_clock)
    with store.write_transaction():
        member = members.get_member(store.conn, member_code)
        member_pk = records.record_id(member)
        same_day = store.conn.execute(
            "SELECT * FROM schedule_availability WHERE member_id = ? AND on_date = ?",
            (member_pk, timeutil.format_date(declared_on)),
        ).fetchall()
        new_span = window if window is not None else (0, 24 * 60)
        for existing in same_day:
            other_span = _declaration_span(existing)
            if new_span[0] < other_span[1] and other_span[0] < new_span[1]:
                raise ConflictError(
                    f"member {member['code']} already declared {existing['kind']} "
                    f"overlapping that window on {timeutil.format_date(declared_on)}",
                    code="availability_conflict",
                )
        new_id = store.insert_audited(
            actor,
            "create",
            "schedule_availability",
            "INSERT INTO schedule_availability(member_id, on_date, kind, start_time, "
            "end_time, notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                member_pk,
                timeutil.format_date(declared_on),
                clean_kind,
                stored_start,
                stored_end,
                clean_notes,
                timeutil.now_stamp(),
            ),
            {
                "member": member["code"],
                "date": timeutil.format_date(declared_on),
                "kind": clean_kind,
            },
        )
        row = store.conn.execute(
            "SELECT a.*, m.code AS member_code FROM schedule_availability a "
            "JOIN members m ON m.id = a.member_id WHERE a.id = ?",
            (new_id,),
        ).fetchone()
    return _availability_dict(row)


def list_availability(
    conn: sqlite3.Connection,
    *,
    member_code: str | None = None,
    on_date: str | None = None,
    kind: str | None = None,
) -> list[dict[str, object]]:
    member_pk = members.member_id(conn, member_code) if member_code else None
    date_text = timeutil.format_date(timeutil.parse_date(on_date, "date")) if on_date else None
    clean_kind = validation.optional_choice(kind, "kind", vocab.SCHEDULE_AVAILABILITY_KINDS)
    return records.list_rows(
        conn,
        "SELECT a.*, m.code AS member_code FROM schedule_availability a "
        "JOIN members m ON m.id = a.member_id "
        "WHERE (? IS NULL OR a.member_id = ?) AND (? IS NULL OR a.on_date = ?) "
        "AND (? IS NULL OR a.kind = ?) ORDER BY a.on_date, m.code, a.start_time",
        (member_pk, member_pk, date_text, date_text, clean_kind, clean_kind),
        AVAILABILITY_FIELDS,
    )


def remove_availability(store: Store, actor: str, declaration_id: int) -> dict[str, object]:
    clean_id = validation.require_int(declaration_id, "id", minimum=1)
    with store.write_transaction():
        row = store.conn.execute(
            "SELECT a.*, m.code AS member_code FROM schedule_availability a "
            "JOIN members m ON m.id = a.member_id WHERE a.id = ?",
            (clean_id,),
        ).fetchone()
        if row is None:
            raise NotFoundError(
                f"no availability declaration with id {clean_id}",
                code="availability_not_found",
            )
        store.conn.execute("DELETE FROM schedule_availability WHERE id = ?", (clean_id,))
        store.audit(
            actor,
            "remove",
            "schedule_availability",
            clean_id,
            {"member": row["member_code"], "date": row["on_date"], "kind": row["kind"]},
        )
    return {"id": clean_id, "member_code": row["member_code"], "removed": True}
