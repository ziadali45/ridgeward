"""Forecast regions: the areas a bulletin speaks for.

A region may link to a patrolled zone, but it is its own geography:
forecast areas follow drainages and aspect, not lift boundaries. A
suspended region keeps its bulletin history and drafts, yet nothing
new may publish for it until it is reactivated.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation, vocab, zones
from ridgeward.errors import ValidationError
from ridgeward.store import Store

_REGION_SELECT = (
    "SELECT r.*, z.code AS zone_code FROM forecast_regions r LEFT JOIN zones z ON z.id = r.zone_id "
)
_REGION_FIELDS = ("id", "code", "zone_code", "name", "status", "notes")

get_region = records.code_getter(
    _REGION_SELECT + "WHERE r.code = ?", _REGION_FIELDS, "forecast region", "region_not_found"
)


def create_region(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    notes: str = "",
    zone_code: str | None = None,
) -> dict[str, object]:
    clean_code = validation.require_code(code, "region code")
    clean_name = validation.require_text(name, "name", max_length=160)
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code) if zone_code else None
        records.ensure_code_available(
            store.conn, "forecast_regions", clean_code, "forecast region", "duplicate_region_code"
        )
        store.insert_audited(
            actor,
            "create",
            "forecast_region",
            "INSERT INTO forecast_regions(code, zone_id, name, status, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, 'active', ?, ?, ?)",
            (clean_code, zone_pk, clean_name, clean_notes, stamp, stamp),
            {"code": clean_code, "zone": zone_code},
        )
    return get_region(store.conn, clean_code)


def set_region_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab.FORECAST_REGION_STATUSES)
    with store.write_transaction():
        region = get_region(store.conn, code)
        if region["status"] == clean_status:
            raise ValidationError(
                f"forecast region {region['code']} is already {clean_status}", code="no_changes"
            )
        store.conn.execute(
            "UPDATE forecast_regions SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), region["id"]),
        )
        store.audit(
            actor,
            "status",
            "forecast_region",
            records.record_id(region),
            {"code": region["code"], "from": region["status"], "to": clean_status},
        )
    return get_region(store.conn, code)


def list_regions(conn: sqlite3.Connection, *, status: str | None = None) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.FORECAST_REGION_STATUSES)
    return records.list_rows(
        conn,
        _REGION_SELECT + "WHERE (? IS NULL OR r.status = ?) ORDER BY r.code",
        (clean_status, clean_status),
        _REGION_FIELDS,
    )
