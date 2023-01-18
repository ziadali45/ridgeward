"""Rescue equipment cache and its inspection checks."""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import members, records, timeutil, validation, vocab, zones
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_EQUIPMENT_SELECT = (
    "SELECT e.*, z.code AS zone_code FROM equipment e LEFT JOIN zones z ON z.id = e.zone_id "
)


def _equipment_dict(row: sqlite3.Row) -> dict[str, object]:
    return records.row_dict(
        row,
        (
            "id",
            "code",
            "name",
            "kind",
            "zone_code",
            "status",
            "serial",
            "last_checked_on",
            "next_due_on",
        ),
    )


def get_equipment(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _EQUIPMENT_SELECT + "WHERE e.code = ?", code, "equipment", "equipment_not_found"
    )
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
    clean_code = validation.require_code(code, "equipment code")
    clean_name = validation.require_text(name, "name", max_length=120)
    clean_kind = validation.require_choice(kind, "kind", vocab.EQUIPMENT_KINDS)
    clean_serial = validation.optional_text(serial, "serial", max_length=64)
    checked = timeutil.parse_date(last_checked_on, "last_checked_on") if last_checked_on else None
    if checked is not None and checked > timeutil.today_utc():
        raise ValidationError("last_checked_on must not be in the future", code="date_in_future")
    interval = vocab.EQUIPMENT_CHECK_INTERVAL_DAYS[clean_kind]
    next_due = checked + timedelta(days=interval) if checked else timeutil.today_utc()
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code) if zone_code else None
        records.ensure_code_available(
            store.conn, "equipment", clean_code, "equipment", "duplicate_equipment_code"
        )
        store.insert_audited(
            actor,
            "create",
            "equipment",
            "INSERT INTO equipment(code, name, kind, zone_id, status, serial, "
            "last_checked_on, next_due_on, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'in_service', ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_name,
                clean_kind,
                zone_pk,
                clean_serial,
                timeutil.format_date(checked) if checked else None,
                timeutil.format_date(next_due),
                stamp,
                stamp,
            ),
            {"code": clean_code},
        )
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
    clean_result = validation.require_choice(result, "result", vocab.CHECK_RESULTS)
    checked = timeutil.parse_date(checked_on, "checked_on") if checked_on else timeutil.today_utc()
    if checked > timeutil.today_utc():
        raise ValidationError("checked_on must not be in the future", code="date_in_future")
    clean_note = validation.optional_text(note, "note", max_length=1000)
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        item = get_equipment(store.conn, code)
        if item["status"] == "retired":
            raise ConflictError(
                f"equipment {item['code']} is retired and takes no checks", code="equipment_retired"
            )
        checker_pk = (
            members.member_id(store.conn, checker_member_code) if checker_member_code else None
        )
        new_id = records.insert(
            store.conn,
            "INSERT INTO equipment_checks(equipment_id, checked_on, result, "
            "checker_member_id, note, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                item["id"],
                timeutil.format_date(checked),
                clean_result,
                checker_pk,
                clean_note,
                stamp,
            ),
        )
        interval = vocab.EQUIPMENT_CHECK_INTERVAL_DAYS[str(item["kind"])]
        new_status = "in_service" if clean_result == "pass" else "out_of_service"
        next_due = checked + timedelta(days=interval)
        store.execute_audited(
            actor,
            "check",
            "equipment",
            records.record_id(item),
            "UPDATE equipment SET status = ?, last_checked_on = ?, next_due_on = ?, "
            "updated_at = ? WHERE id = ?",
            (
                new_status,
                timeutil.format_date(checked),
                timeutil.format_date(next_due),
                stamp,
                item["id"],
            ),
            {"code": item["code"], "result": clean_result, "check_id": new_id},
        )
    return get_equipment(store.conn, code)


def retire_equipment(store: Store, actor: str, code: str) -> dict[str, object]:
    with store.write_transaction():
        item = get_equipment(store.conn, code)
        if item["status"] == "retired":
            raise ValidationError(f"equipment {item['code']} is already retired", code="no_changes")
        store.execute_audited(
            actor,
            "retire",
            "equipment",
            records.record_id(item),
            "UPDATE equipment SET status = 'retired', updated_at = ? WHERE id = ?",
            (timeutil.now_stamp(), item["id"]),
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
    clean_status = validation.optional_choice(status, "status", vocab.EQUIPMENT_STATUSES)
    clean_kind = validation.optional_choice(kind, "kind", vocab.EQUIPMENT_KINDS)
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
