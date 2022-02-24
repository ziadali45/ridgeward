"""Zones: trails, lifts, bowls, and other patrolled areas."""

from __future__ import annotations

import sqlite3

from ridgeward import audit, vocab
from ridgeward.errors import DuplicateError, NotFoundError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_datetime, now_utc
from ridgeward.validation import (
    escape_like,
    optional_int,
    optional_text,
    require_choice,
    require_code,
    require_text,
)

ZONE_FIELDS = ("code", "name", "kind", "difficulty", "status", "elevation_m", "notes")


def _zone_dict(row: sqlite3.Row) -> dict[str, object]:
    return {field: row[field] for field in ("id", *ZONE_FIELDS, "created_at", "updated_at")}


def get_zone(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    normalized = require_code(code, "zone code")
    row = conn.execute("SELECT * FROM zones WHERE code = ?", (normalized,)).fetchone()
    if row is None:
        raise NotFoundError(f"no zone with code {normalized}", code="zone_not_found")
    return _zone_dict(row)


def zone_id(conn: sqlite3.Connection, code: str) -> int:
    return int(str(get_zone(conn, code)["id"]))


def create_zone(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    difficulty: str = "unrated",
    status: str = "open",
    elevation_m: int | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "zone code")
    clean_name = require_text(name, "name", max_length=120)
    clean_kind = require_choice(kind, "kind", vocab.ZONE_KINDS)
    clean_difficulty = require_choice(difficulty, "difficulty", vocab.ZONE_DIFFICULTIES)
    clean_status = require_choice(status, "status", vocab.ZONE_STATUSES)
    clean_elevation = optional_int(elevation_m, "elevation_m", minimum=0, maximum=9000)
    clean_notes = optional_text(notes, "notes")
    stamp = format_datetime(now_utc())
    with store.write_transaction():
        existing = store.conn.execute(
            "SELECT id FROM zones WHERE code = ?", (clean_code,)
        ).fetchone()
        if existing is not None:
            raise DuplicateError(
                f"zone code {clean_code} already exists", code="duplicate_zone_code"
            )
        cursor = store.conn.execute(
            "INSERT INTO zones(code, name, kind, difficulty, status, elevation_m, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_name,
                clean_kind,
                clean_difficulty,
                clean_status,
                clean_elevation,
                clean_notes,
                stamp,
                stamp,
            ),
        )
        new_id = int(cursor.lastrowid or 0)
        audit.record(store.conn, actor, "create", "zone", new_id, {"code": clean_code})
    return get_zone(store.conn, clean_code)


def set_zone_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = require_choice(status, "status", vocab.ZONE_STATUSES)
    with store.write_transaction():
        zone = get_zone(store.conn, code)
        if zone["status"] == clean_status:
            raise ValidationError(
                f"zone {zone['code']} is already {clean_status}", code="no_changes"
            )
        store.conn.execute(
            "UPDATE zones SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, format_datetime(now_utc()), zone["id"]),
        )
        audit.record(
            store.conn,
            actor,
            "status",
            "zone",
            int(str(zone["id"])),
            {"code": zone["code"], "from": zone["status"], "to": clean_status},
        )
    return get_zone(store.conn, code)


def list_zones(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    kind: str | None = None,
    search: str | None = None,
    limit: int = 500,
) -> list[dict[str, object]]:
    clean_status = require_choice(status, "status", vocab.ZONE_STATUSES) if status else None
    clean_kind = require_choice(kind, "kind", vocab.ZONE_KINDS) if kind else None
    pattern = f"%{escape_like(search.strip())}%" if search and search.strip() else None
    rows = conn.execute(
        "SELECT * FROM zones WHERE (? IS NULL OR status = ?) "
        "AND (? IS NULL OR kind = ?) "
        "AND (? IS NULL OR name LIKE ? ESCAPE '\\' OR code LIKE ? ESCAPE '\\') "
        "ORDER BY code LIMIT ?",
        (clean_status, clean_status, clean_kind, clean_kind, pattern, pattern, pattern, limit),
    ).fetchall()
    return [_zone_dict(row) for row in rows]
