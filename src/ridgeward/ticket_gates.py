"""Entry gates: where passes are scanned.

A gate sits in one zone, charges points passes a fixed points cost
per accepted scan, and refuses a repeat scan of the same pass
inside its duplicate window. A closed gate refuses every scan
until it is reopened; closing a gate never rewrites past scans.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, terrain_common, timeutil, validation, zones
from ridgeward import vocab_ticketing as vocab
from ridgeward.store import Store

_GATE_SELECT = (
    "SELECT g.*, z.code AS zone_code, "
    "(SELECT COUNT(*) FROM ticket_scans s WHERE s.gate_id = g.id) AS scans_total, "
    "(SELECT COUNT(*) FROM ticket_scans s WHERE s.gate_id = g.id "
    "AND s.result = 'accepted') AS accepted_scans, "
    "(SELECT COUNT(*) FROM ticket_scans s WHERE s.gate_id = g.id "
    "AND s.result = 'refused') AS refused_scans, "
    "(SELECT COALESCE(SUM(s.points_deducted), 0) FROM ticket_scans s "
    "WHERE s.gate_id = g.id) AS points_deducted_total, "
    "(SELECT MAX(s.scanned_at) FROM ticket_scans s WHERE s.gate_id = g.id) "
    "AS last_scan_at FROM ticket_gates g JOIN zones z ON z.id = g.zone_id "
)
_GATE_FIELDS_TEXT = (
    "id code zone_code name points_cost duplicate_window_minutes status scans_total "
    "accepted_scans refused_scans points_deducted_total last_scan_at notes"
)
_GATE_FIELDS: tuple[str, ...] = tuple(_GATE_FIELDS_TEXT.split())


def get_gate(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _GATE_SELECT + "WHERE g.code = ?", code, "ticket gate", "gate_not_found"
    )
    return records.row_dict(row, _GATE_FIELDS)


def _points_cost(value: int) -> int:
    return validation.require_int(
        value, "points_cost", minimum=1, maximum=vocab.MAX_GATE_POINTS_COST
    )


def _duplicate_window(value: int) -> int:
    return validation.require_int(
        value,
        "duplicate_window_minutes",
        minimum=0,
        maximum=vocab.MAX_DUPLICATE_WINDOW_MINUTES,
    )


def create_gate(
    store: Store,
    actor: str,
    *,
    code: str,
    zone_code: str,
    name: str,
    points_cost: int = 1,
    duplicate_window_minutes: int = vocab.DEFAULT_DUPLICATE_WINDOW_MINUTES,
    status: str = "open",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "gate code")
    clean_name = validation.require_text(name, "name", max_length=160)
    clean_status = validation.require_choice(status, "status", vocab.GATE_STATUSES)
    cost = _points_cost(points_cost)
    window = _duplicate_window(duplicate_window_minutes)
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code)
        records.ensure_code_available(
            store.conn, "ticket_gates", clean_code, "ticket gate", "duplicate_gate_code"
        )
        store.insert_audited(
            actor,
            "create",
            "ticket_gate",
            "INSERT INTO ticket_gates(code, zone_id, name, points_cost, "
            "duplicate_window_minutes, status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                zone_pk,
                clean_name,
                cost,
                window,
                clean_status,
                validation.optional_text(notes, "notes"),
                stamp,
                stamp,
            ),
            {"code": clean_code, "zone": zone_code, "points_cost": cost},
        )
    return get_gate(store.conn, clean_code)


def list_gates(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    zone_code: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.GATE_STATUSES)
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _GATE_SELECT
        + "WHERE (? IS NULL OR g.status = ?) AND (? IS NULL OR g.zone_id = ?) "
        "AND (? IS NULL OR g.code LIKE ? ESCAPE '\\' OR g.name LIKE ? ESCAPE '\\') "
        "ORDER BY g.code",
        (clean_status,) * 2 + (zone_pk,) * 2 + (pattern,) * 3,
    ).fetchall()
    return [records.row_dict(row, _GATE_FIELDS) for row in rows]


def update_gate(
    store: Store,
    actor: str,
    code: str,
    *,
    name: str | None = None,
    points_cost: int | None = None,
    duplicate_window_minutes: int | None = None,
    status: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Correct a gate, reprice its points cost, or open/close it."""
    updates: dict[str, object] = {}
    if name is not None:
        updates["name"] = validation.require_text(name, "name", max_length=160)
    if points_cost is not None:
        updates["points_cost"] = _points_cost(points_cost)
    if duplicate_window_minutes is not None:
        updates["duplicate_window_minutes"] = _duplicate_window(duplicate_window_minutes)
    if status is not None:
        updates["status"] = validation.require_choice(status, "status", vocab.GATE_STATUSES)
    if notes is not None:
        updates["notes"] = validation.optional_text(notes, "notes")
    with store.write_transaction():
        gate = get_gate(store.conn, code)
        terrain_common.apply_updates(
            store, actor, table="ticket_gates", entity="ticket_gate", record=gate, updates=updates
        )
    return get_gate(store.conn, code)
