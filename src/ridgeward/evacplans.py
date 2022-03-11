"""Lift evacuation plans: one per lift, with chair and seat counts."""

from __future__ import annotations

import sqlite3

from ridgeward import audit, records, vocab, zones
from ridgeward.errors import ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_datetime, now_utc
from ridgeward.validation import (
    optional_text,
    require_choice,
    require_code,
    require_int,
    require_text,
)

_PLAN_SELECT = (
    "SELECT p.*, z.code AS zone_code FROM evacuation_plans p JOIN zones z ON z.id = p.zone_id "
)
_PLAN_FIELDS = (
    "id",
    "code",
    "zone_code",
    "name",
    "chair_count",
    "seats_per_chair",
    "status",
    "notes",
)


def get_plan(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _PLAN_SELECT + "WHERE p.code = ?", code, "evacuation plan", "evac_plan_not_found"
    )
    return records.row_dict(row, _PLAN_FIELDS)


def create_plan(
    store: Store,
    actor: str,
    *,
    code: str,
    zone_code: str,
    name: str,
    chair_count: int,
    seats_per_chair: int = 4,
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "evacuation plan code")
    clean_name = require_text(name, "name", max_length=120)
    clean_chairs = require_int(chair_count, "chair_count", minimum=1, maximum=1000)
    clean_seats = require_int(seats_per_chair, "seats_per_chair", minimum=1, maximum=12)
    clean_notes = optional_text(notes, "notes")
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        zone = zones.get_zone(store.conn, zone_code)
        if zone["kind"] != "lift":
            raise ValidationError(
                f"zone {zone['code']} is a {zone['kind']}, not a lift; "
                "evacuation plans belong to lifts",
                code="zone_not_lift",
            )
        records.ensure_code_available(
            store.conn,
            "evacuation_plans",
            clean_code,
            "evacuation plan",
            "duplicate_evac_plan_code",
        )
        cursor = store.conn.execute(
            "INSERT INTO evacuation_plans(code, zone_id, name, chair_count, "
            "seats_per_chair, status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?)",
            (
                clean_code,
                records.record_id(zone),
                clean_name,
                clean_chairs,
                clean_seats,
                clean_notes,
                stamp,
                stamp,
            ),
        )
        audit.record(
            store.conn,
            actor,
            "create",
            "evacuation_plan",
            int(cursor.lastrowid or 0),
            {"code": clean_code, "zone": zone["code"], "chairs": clean_chairs},
        )
    return get_plan(store.conn, clean_code)


def list_plans(conn: sqlite3.Connection, *, status: str | None = None) -> list[dict[str, object]]:
    clean_status = require_choice(status, "status", vocab.EVAC_PLAN_STATUSES) if status else None
    rows = conn.execute(
        _PLAN_SELECT + "WHERE (? IS NULL OR p.status = ?) ORDER BY p.code",
        (clean_status, clean_status),
    ).fetchall()
    return [records.row_dict(row, _PLAN_FIELDS) for row in rows]
