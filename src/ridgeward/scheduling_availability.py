"""Member availability declarations.

scheduling holds coverage requirements; this module holds
what members declare about themselves. Unavailable always
wins, a windowed declaration only covers its window, and no
declaration means ordinarily available."""

from __future__ import annotations

from ridgeward import members, records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, NotFoundError, ValidationError
from ridgeward.schedule_clock import format_clock, parse_clock
from ridgeward.store import Store

AVAILABILITY_FIELDS = ("id", "member_code", "on_date", "kind", "start_time", "end_time", "notes")


def _availability_dict(row: records.Row) -> dict[str, object]:
    return records.row_dict(row, AVAILABILITY_FIELDS)


def _declaration_span(row: records.Row) -> tuple[int, int]:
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
    conn: records.Connection,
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
        store.execute_audited(
            actor,
            "remove",
            "schedule_availability",
            clean_id,
            "DELETE FROM schedule_availability WHERE id = ?",
            (clean_id,),
            {"member": row["member_code"], "date": row["on_date"], "kind": row["kind"]},
        )
    return {"id": clean_id, "member_code": row["member_code"], "removed": True}
