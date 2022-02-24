"""Rescue equipment cache and its inspection checks."""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import audit, members, vocab, zones
from ridgeward.errors import ConflictError, DuplicateError, NotFoundError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_date, format_datetime, now_utc, parse_date, today_utc
from ridgeward.validation import optional_text, require_choice, require_code, require_text

_EQUIPMENT_SELECT = (
    "SELECT e.*, z.code AS zone_code FROM equipment e LEFT JOIN zones z ON z.id = e.zone_id "
)


def _equipment_dict(row: sqlite3.Row) -> dict[str, object]:
    return {
        "id": row["id"],
        "code": row["code"],
        "name": row["name"],
        "kind": row["kind"],
        "zone_code": row["zone_code"],
        "status": row["status"],
        "serial": row["serial"],
        "last_checked_on": row["last_checked_on"],
        "next_due_on": row["next_due_on"],
    }


def get_equipment(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    normalized = require_code(code, "equipment code")
    row = conn.execute(_EQUIPMENT_SELECT + "WHERE e.code = ?", (normalized,)).fetchone()
    if row is None:
        raise NotFoundError(f"no equipment with code {normalized}", code="equipment_not_found")
    return _equipment_dict(row)


def create_equipment(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    zone_code: str | None = None,
    serial: str = "",
    last_checked_on: str | None = None,
) -> dict[str, object]:
    clean_code = require_code(code, "equipment code")
    clean_name = require_text(name, "name", max_length=120)
    clean_kind = require_choice(kind, "kind", vocab.EQUIPMENT_KINDS)
    clean_serial = optional_text(serial, "serial", max_length=64)
    checked = parse_date(last_checked_on, "last_checked_on") if last_checked_on else None
    if checked is not None and checked > today_utc():
        raise ValidationError("last_checked_on must not be in the future", code="date_in_future")
    interval = vocab.EQUIPMENT_CHECK_INTERVAL_DAYS[clean_kind]
    next_due = checked + timedelta(days=interval) if checked else today_utc()
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code) if zone_code else None
        existing = store.conn.execute(
            "SELECT id FROM equipment WHERE code = ?", (clean_code,)
        ).fetchone()
        if existing is not None:
            raise DuplicateError(
                f"equipment code {clean_code} already exists",
                code="duplicate_equipment_code",
            )
        cursor = store.conn.execute(
            "INSERT INTO equipment(code, name, kind, zone_id, status, serial, "
            "last_checked_on, next_due_on, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'in_service', ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_name,
                clean_kind,
                zone_pk,
                clean_serial,
                format_date(checked) if checked else None,
                format_date(next_due),
                stamp,
                stamp,
            ),
        )
        new_id = int(cursor.lastrowid or 0)
        audit.record(store.conn, actor, "create", "equipment", new_id, {"code": clean_code})
    return get_equipment(store.conn, clean_code)


def record_check(
    store: Store,
    actor: str,
    *,
    code: str,
    result: str,
    checked_on: str | None = None,
    checker_member_code: str | None = None,
    note: str = "",
) -> dict[str, object]:
    clean_result = require_choice(result, "result", vocab.CHECK_RESULTS)
    checked = parse_date(checked_on, "checked_on") if checked_on else today_utc()
    if checked > today_utc():
        raise ValidationError("checked_on must not be in the future", code="date_in_future")
    clean_note = optional_text(note, "note", max_length=1000)
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        item = get_equipment(store.conn, code)
        if item["status"] == "retired":
            raise ConflictError(
                f"equipment {item['code']} is retired and takes no checks",
                code="equipment_retired",
            )
        checker_pk = (
            members.member_id(store.conn, checker_member_code) if checker_member_code else None
        )
        cursor = store.conn.execute(
            "INSERT INTO equipment_checks(equipment_id, checked_on, result, "
            "checker_member_id, note, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (item["id"], format_date(checked), clean_result, checker_pk, clean_note, stamp),
        )
        check_id = int(cursor.lastrowid or 0)
        interval = vocab.EQUIPMENT_CHECK_INTERVAL_DAYS[str(item["kind"])]
        new_status = "in_service" if clean_result == "pass" else "out_of_service"
        next_due = checked + timedelta(days=interval)
        store.conn.execute(
            "UPDATE equipment SET status = ?, last_checked_on = ?, next_due_on = ?, "
            "updated_at = ? WHERE id = ?",
            (new_status, format_date(checked), format_date(next_due), stamp, item["id"]),
        )
        audit.record(
            store.conn,
            actor,
            "check",
            "equipment",
            int(str(item["id"])),
            {"code": item["code"], "result": clean_result, "check_id": check_id},
        )
    return get_equipment(store.conn, code)


def retire_equipment(store: Store, actor: str, code: str) -> dict[str, object]:
    with store.write_transaction():
        item = get_equipment(store.conn, code)
        if item["status"] == "retired":
            raise ValidationError(f"equipment {item['code']} is already retired", code="no_changes")
        store.conn.execute(
            "UPDATE equipment SET status = 'retired', updated_at = ? WHERE id = ?",
            (format_datetime(now_utc()), item["id"]),
        )
        audit.record(
            store.conn,
            actor,
            "retire",
            "equipment",
            int(str(item["id"])),
            {"code": item["code"]},
        )
    return get_equipment(store.conn, code)


def list_equipment(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    kind: str | None = None,
    zone_code: str | None = None,
    limit: int = 500,
) -> list[dict[str, object]]:
    clean_status = require_choice(status, "status", vocab.EQUIPMENT_STATUSES) if status else None
    clean_kind = require_choice(kind, "kind", vocab.EQUIPMENT_KINDS) if kind else None
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    rows = conn.execute(
        _EQUIPMENT_SELECT + "WHERE (? IS NULL OR e.status = ?) AND (? IS NULL OR e.kind = ?) "
        "AND (? IS NULL OR e.zone_id = ?) ORDER BY e.code LIMIT ?",
        (clean_status, clean_status, clean_kind, clean_kind, zone_pk, zone_pk, limit),
    ).fetchall()
    return [_equipment_dict(row) for row in rows]


def check_history(conn: sqlite3.Connection, code: str) -> list[dict[str, object]]:
    item = get_equipment(conn, code)
    rows = conn.execute(
        "SELECT c.id, c.checked_on, c.result, m.code AS checker_member_code, c.note "
        "FROM equipment_checks c LEFT JOIN members m ON m.id = c.checker_member_id "
        "WHERE c.equipment_id = ? ORDER BY c.checked_on DESC, c.id DESC",
        (item["id"],),
    ).fetchall()
    return [dict(row) for row in rows]
