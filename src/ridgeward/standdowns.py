"""Stand-downs: formal rest orders that block shift assignment.

A lead orders a member off duty for an inclusive date range with a
reason category. The stored status is ``active`` or ``cleared``;
``expired`` is derived at read time when an uncleared order's end date
has passed, so the record never claims a clearance nobody made.
Clearing requires a lead who is not the member themselves. While an
order is active, :func:`active_standdown_on` is the single check the
shift assignment path consults.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import members, records, timeutil, validation, vocab_wellness
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_SELECT = (
    "SELECT d.*, m.code AS member_code, o.code AS ordered_by_code, "
    "c.code AS cleared_by_code FROM stand_downs d "
    "JOIN members m ON m.id = d.member_id "
    "JOIN members o ON o.id = d.ordered_by_id "
    "LEFT JOIN members c ON c.id = d.cleared_by_id "
)
__FIELDS_TEXT = (
    "id code member_code ordered_by_code starts_on ends_on reason "
    "cleared_by_code cleared_on notes"
)
_FIELDS: tuple[str, ...] = tuple(__FIELDS_TEXT.split())


def _derived_status(row: sqlite3.Row, as_of: date) -> str:
    if str(row["status"]) == "cleared":
        return "cleared"
    if timeutil.parse_stored_date(str(row["ends_on"])) < as_of:
        return "expired"
    return "active"


def _dict(row: sqlite3.Row, as_of: date) -> dict[str, object]:
    record = records.row_dict(row, _FIELDS)
    record["status"] = _derived_status(row, as_of)
    record["days"] = (
        timeutil.parse_stored_date(str(row["ends_on"]))
        - timeutil.parse_stored_date(str(row["starts_on"]))
    ).days + 1
    return record


def _as_of(value: str | None) -> date:
    return timeutil.parse_date(value, "as_of") if value else timeutil.today_utc()


def _require_lead(conn: sqlite3.Connection, code: str, what: str) -> dict[str, object]:
    member = members.get_member(conn, code)
    if member["role"] != "lead":
        raise ConflictError(
            f"member {member['code']} is a {member['role']}; only a lead may {what}",
            code="standdown_requires_lead",
        )
    return member


def create_standdown(
    store: Store,
    actor: str,
    *,
    code: str,
    member_code: str,
    ordered_by_code: str,
    starts_on: str,
    ends_on: str,
    reason: str,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "stand-down code")
    starts = timeutil.parse_date(starts_on, "starts_on")
    ends = timeutil.parse_date(ends_on, "ends_on")
    if ends < starts:
        raise ValidationError(
            "ends_on must not be before starts_on", code="standdown_window_invalid"
        )
    clean_reason = validation.require_choice(reason, "reason", vocab_wellness.STANDDOWN_REASONS)
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        member = members.get_member(store.conn, member_code)
        ordered_by = _require_lead(store.conn, ordered_by_code, "order a stand-down")
        records.ensure_code_available(
            store.conn,
            "stand_downs",
            clean_code,
            label="stand-down",
            error_code="duplicate_standdown_code",
        )
        overlap = store.conn.execute(
            "SELECT code, starts_on, ends_on FROM stand_downs WHERE member_id = ? "
            "AND status = 'active' AND starts_on <= ? AND ends_on >= ? "
            "ORDER BY starts_on LIMIT 1",
            (member["id"], ends.isoformat(), starts.isoformat()),
        ).fetchone()
        if overlap is not None:
            raise ConflictError(
                f"member {member['code']} already has active stand-down {overlap['code']} "
                f"({overlap['starts_on']} to {overlap['ends_on']}) overlapping this order",
                code="standdown_overlap",
            )
        store.insert_audited(
            actor,
            "create",
            "stand_down",
            "INSERT INTO stand_downs(code, member_id, ordered_by_id, starts_on, ends_on, "
            "reason, status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)",
            (
                clean_code,
                member["id"],
                ordered_by["id"],
                starts.isoformat(),
                ends.isoformat(),
                clean_reason,
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "member": member["code"], "reason": clean_reason},
        )
    return get_standdown(store.conn, clean_code)


def get_standdown(
    conn: sqlite3.Connection, code: str, *, as_of: str | None = None
) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _SELECT + "WHERE d.code = ?", code, "stand-down", "standdown_not_found"
    )
    return _dict(row, _as_of(as_of))


def list_standdowns(
    conn: sqlite3.Connection,
    *,
    member_code: str | None = None,
    status: str | None = None,
    reason: str | None = None,
    as_of: str | None = None,
) -> list[dict[str, object]]:
    day = _as_of(as_of)
    member_pk = members.member_id(conn, member_code) if member_code else None
    clean_status = validation.optional_choice(status, "status", vocab_wellness.STANDDOWN_STATUSES)
    clean_reason = validation.optional_choice(reason, "reason", vocab_wellness.STANDDOWN_REASONS)
    rows = conn.execute(
        _SELECT + "WHERE (? IS NULL OR d.member_id = ?) AND (? IS NULL OR d.reason = ?) "
        "ORDER BY d.starts_on, d.code",
        (member_pk, member_pk, clean_reason, clean_reason),
    ).fetchall()
    records_out = [_dict(row, day) for row in rows]
    if clean_status:
        records_out = [row for row in records_out if row["status"] == clean_status]
    return records_out


def active_on(conn: sqlite3.Connection, *, on_date: str | None = None) -> list[dict[str, object]]:
    """Orders covering one date (stored active and spanning it)."""
    day = timeutil.parse_date(on_date, "on_date") if on_date else timeutil.today_utc()
    rows = conn.execute(
        _SELECT + "WHERE d.status = 'active' AND d.starts_on <= ? AND d.ends_on >= ? "
        "ORDER BY m.code, d.code",
        (day.isoformat(), day.isoformat()),
    ).fetchall()
    return [_dict(row, day) for row in rows]


def active_standdown_on(
    conn: sqlite3.Connection, member_pk: int, on_date: date
) -> dict[str, object] | None:
    """The active order covering ``on_date`` for a member, if any."""
    row = conn.execute(
        _SELECT + "WHERE d.member_id = ? AND d.status = 'active' "
        "AND d.starts_on <= ? AND d.ends_on >= ? ORDER BY d.starts_on LIMIT 1",
        (member_pk, on_date.isoformat(), on_date.isoformat()),
    ).fetchone()
    return _dict(row, on_date) if row is not None else None


def clear_standdown(
    store: Store,
    actor: str,
    code: str,
    *,
    cleared_by_code: str,
    cleared_on: str | None = None,
) -> dict[str, object]:
    day = timeutil.parse_date(cleared_on, "cleared_on") if cleared_on else timeutil.today_utc()
    with store.write_transaction():
        row = records.fetch_by_code(
            store.conn, _SELECT + "WHERE d.code = ?", code, "stand-down", "standdown_not_found"
        )
        current = _dict(row, day)
        if current["status"] != "active":
            raise ConflictError(
                f"stand-down {current['code']} is {current['status']} and cannot be cleared",
                code="standdown_not_active",
            )
        if day < timeutil.parse_stored_date(str(row["starts_on"])):
            raise ValidationError(
                "cleared_on must not be before starts_on", code="standdown_window_invalid"
            )
        cleared_by = _require_lead(store.conn, cleared_by_code, "clear a stand-down")
        if cleared_by["id"] == row["member_id"]:
            raise ConflictError(
                f"member {cleared_by['code']} cannot clear their own stand-down",
                code="standdown_self_clear",
            )
        store.conn.execute(
            "UPDATE stand_downs SET status = 'cleared', cleared_by_id = ?, cleared_on = ?, "
            "updated_at = ? WHERE id = ?",
            (cleared_by["id"], day.isoformat(), timeutil.now_stamp(), row["id"]),
        )
        store.audit(
            actor,
            "clear",
            "stand_down",
            int(row["id"]),
            {
                "code": current["code"],
                "member": current["member_code"],
                "cleared_by": cleared_by["code"],
            },
        )
    return get_standdown(store.conn, code, as_of=day.isoformat())
