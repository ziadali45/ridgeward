"""Roster availability blocks and payroll summaries.

Availability blocks feed shift assignment: a member on time off or marked
unavailable cannot be rostered over the block. Payroll is exact integer
arithmetic in USD cents: minutes at the hourly rate, with hours beyond
forty in an ISO week paid at time-and-a-half.
"""

from __future__ import annotations

import sqlite3

from ridgeward import members, records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, NotFoundError, ValidationError
from ridgeward.store import Store

OVERTIME_WEEKLY_MINUTES = 40 * 60


def add_availability(
    store: Store,
    actor: str,
    *,
    member_code: str,
    kind: str,
    starts_at: str,
    ends_at: str,
    reason: str = "",
) -> dict[str, object]:
    clean_kind = validation.require_choice(kind, "kind", vocab.AVAILABILITY_KINDS)
    starts = timeutil.parse_datetime(starts_at, "starts_at")
    ends = timeutil.parse_datetime(ends_at, "ends_at")
    if ends <= starts:
        raise ValidationError("ends_at must be after starts_at", code="shift_window_invalid")
    clean_reason = validation.optional_text(reason, "reason", max_length=500)
    with store.write_transaction():
        member = members.get_member(store.conn, member_code)
        overlap = store.conn.execute(
            "SELECT id, kind FROM availability_blocks WHERE member_id = ? "
            "AND starts_at < ? AND ends_at > ?",
            (
                records.record_id(member),
                timeutil.format_datetime(ends),
                timeutil.format_datetime(starts),
            ),
        ).fetchone()
        if overlap is not None:
            raise ConflictError(
                f"member {member['code']} already has a {overlap['kind']} block "
                "overlapping that window",
                code="availability_overlap",
            )
        new_id = records.insert(
            store.conn,
            "INSERT INTO availability_blocks(member_id, kind, starts_at, ends_at, "
            "reason, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                records.record_id(member),
                clean_kind,
                timeutil.format_datetime(starts),
                timeutil.format_datetime(ends),
                clean_reason,
                timeutil.now_stamp(),
            ),
        )
        store.audit(
            actor,
            "availability",
            "member",
            records.record_id(member),
            {"member": member["code"], "kind": clean_kind},
        )
    return {
        "id": new_id,
        "member_code": member["code"],
        "kind": clean_kind,
        "starts_at": timeutil.format_datetime(starts),
        "ends_at": timeutil.format_datetime(ends),
        "reason": clean_reason,
    }


def list_availability(
    conn: sqlite3.Connection, *, member_code: str | None = None
) -> list[dict[str, object]]:
    member_pk = records.record_id(members.get_member(conn, member_code)) if member_code else None
    rows = conn.execute(
        "SELECT b.*, m.code AS member_code FROM availability_blocks b "
        "JOIN members m ON m.id = b.member_id "
        "WHERE (? IS NULL OR b.member_id = ?) ORDER BY b.starts_at, m.code",
        (member_pk, member_pk),
    ).fetchall()
    fields = ("id", "member_code", "kind", "starts_at", "ends_at", "reason")
    return [records.row_dict(row, fields) for row in rows]


def remove_availability(store: Store, actor: str, block_id: int) -> dict[str, object]:
    clean_id = validation.require_int(block_id, "block_id", minimum=1)
    with store.write_transaction():
        row = store.conn.execute(
            "SELECT b.*, m.code AS member_code FROM availability_blocks b "
            "JOIN members m ON m.id = b.member_id WHERE b.id = ?",
            (clean_id,),
        ).fetchone()
        if row is None:
            raise NotFoundError(
                f"no availability block with id {clean_id}", code="availability_not_found"
            )
        store.conn.execute("DELETE FROM availability_blocks WHERE id = ?", (clean_id,))
        store.audit(
            actor,
            "availability_remove",
            "member",
            int(row["member_id"]),
            {"member": row["member_code"], "block_id": clean_id},
        )
    return {"id": clean_id, "member_code": row["member_code"], "removed": True}


def blocking_block(
    conn: sqlite3.Connection, member_pk: int, starts_at: str, ends_at: str
) -> sqlite3.Row | None:
    """The availability block covering a window, if any (shift assignment)."""
    row: sqlite3.Row | None = conn.execute(
        "SELECT kind, starts_at, ends_at FROM availability_blocks "
        "WHERE member_id = ? AND kind IN ('time_off', 'unavailable') "
        "AND starts_at < ? AND ends_at > ? ORDER BY starts_at LIMIT 1",
        (member_pk, ends_at, starts_at),
    ).fetchone()
    return row


def declared_unavailable(
    conn: sqlite3.Connection, member_pk: int, starts_at: str, ends_at: str
) -> sqlite3.Row | None:
    """A schedule-availability 'unavailable' declaration covering a window.

    The planner and direct shift assignment must honour the same
    declarations: a member who declared a day (or part of it)
    unavailable to the planner cannot be hand-assigned over it either.
    A declaration with no window covers its whole date; a windowed one
    covers only the overlap with the shift window on that date.
    """
    start = timeutil.parse_stored_datetime(starts_at)
    end = timeutil.parse_stored_datetime(ends_at)
    row: sqlite3.Row | None = conn.execute(
        "SELECT on_date, start_time, end_time FROM schedule_availability "
        "WHERE member_id = ? AND kind = 'unavailable' AND on_date BETWEEN ? AND ? "
        "AND (start_time IS NULL OR (on_date || 'T' || start_time) < ? "
        "AND (on_date || 'T' || end_time) > ?) ORDER BY on_date LIMIT 1",
        (member_pk, start.date().isoformat(), end.date().isoformat(), ends_at, starts_at),
    ).fetchone()
    return row


def set_pay_rate(
    store: Store, actor: str, *, member_code: str, hourly_rate_cents: int, effective_from: str
) -> dict[str, object]:
    clean_rate = validation.require_int(
        hourly_rate_cents, "hourly_rate_cents", minimum=1, maximum=1000000
    )
    effective = timeutil.parse_date(effective_from, "effective_from")
    with store.write_transaction():
        member = members.get_member(store.conn, member_code)
        store.conn.execute(
            "INSERT INTO pay_rates(member_id, hourly_rate_cents, effective_from, "
            "created_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(member_id, effective_from) DO UPDATE SET "
            "hourly_rate_cents = excluded.hourly_rate_cents",
            (
                records.record_id(member),
                clean_rate,
                timeutil.format_date(effective),
                timeutil.now_stamp(),
            ),
        )
        store.audit(
            actor,
            "pay_rate",
            "member",
            records.record_id(member),
            {"member": member["code"], "hourly_rate_cents": clean_rate},
        )
    return {
        "member_code": member["code"],
        "hourly_rate_cents": clean_rate,
        "effective_from": timeutil.format_date(effective),
    }


def list_pay_rates(
    conn: sqlite3.Connection, *, member_code: str | None = None
) -> list[dict[str, object]]:
    member_pk = records.record_id(members.get_member(conn, member_code)) if member_code else None
    rows = conn.execute(
        "SELECT p.*, m.code AS member_code FROM pay_rates p "
        "JOIN members m ON m.id = p.member_id "
        "WHERE (? IS NULL OR p.member_id = ?) ORDER BY m.code, p.effective_from",
        (member_pk, member_pk),
    ).fetchall()
    fields = ("id", "member_code", "hourly_rate_cents", "effective_from")
    return [records.row_dict(row, fields) for row in rows]


def payroll_summary(
    conn: sqlite3.Connection, *, from_at: str, to_at: str
) -> list[dict[str, object]]:
    """Gross pay per member for rostered shifts starting in the window.

    Minutes are aggregated per member per ISO week in SQL; the overtime
    split and cent arithmetic happen here with integers only. The rate
    is the latest one effective on or before the window start; members
    without a rate are reported with null pay, never silently zero.
    """
    start = timeutil.parse_datetime(from_at, "from")
    end = timeutil.parse_datetime(to_at, "to")
    if end <= start:
        raise ValidationError("--to must be after --from", code="shift_window_invalid")
    rows = conn.execute(
        "SELECT m.code AS member_code, m.name AS member_name, "
        "strftime('%Y-%W', s.starts_at) AS week, "
        "SUM(CAST(ROUND((julianday(s.ends_at) - julianday(s.starts_at)) * 24 * 60) AS INTEGER)) "
        "  AS minutes, "
        "(SELECT p.hourly_rate_cents FROM pay_rates p WHERE p.member_id = m.id "
        " AND p.effective_from <= date(?) ORDER BY p.effective_from DESC LIMIT 1) "
        "  AS hourly_rate_cents "
        "FROM assignments a JOIN shifts s ON s.id = a.shift_id "
        "JOIN members m ON m.id = a.member_id "
        "WHERE a.status IN ('assigned', 'confirmed', 'completed') "
        "AND s.status != 'cancelled' AND s.starts_at >= ? AND s.starts_at < ? "
        "GROUP BY m.id, week ORDER BY m.code, week",
        (
            timeutil.format_datetime(start),
            timeutil.format_datetime(start),
            timeutil.format_datetime(end),
        ),
    ).fetchall()
    by_member: dict[str, dict[str, object]] = {}
    for row in rows:
        entry = by_member.setdefault(
            str(row["member_code"]),
            {
                "member_code": row["member_code"],
                "member_name": row["member_name"],
                "hourly_rate_cents": row["hourly_rate_cents"],
                "total_minutes": 0,
                "regular_minutes": 0,
                "overtime_minutes": 0,
                "gross_cents": None,
            },
        )
        minutes = int(row["minutes"])
        regular = min(minutes, OVERTIME_WEEKLY_MINUTES)
        entry["total_minutes"] = int(str(entry["total_minutes"])) + minutes
        entry["regular_minutes"] = int(str(entry["regular_minutes"])) + regular
        entry["overtime_minutes"] = int(str(entry["overtime_minutes"])) + (minutes - regular)
    for entry in by_member.values():
        rate = entry["hourly_rate_cents"]
        if rate is not None:
            regular = int(str(entry["regular_minutes"]))
            overtime = int(str(entry["overtime_minutes"]))
            # (regular*rate + overtime*rate*1.5) / 60, exact integer math.
            entry["gross_cents"] = (
                2 * regular * int(str(rate)) + 3 * overtime * int(str(rate))
            ) // 120
    return [by_member[code] for code in sorted(by_member)]
