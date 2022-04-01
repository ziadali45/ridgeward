"""Trailhead registers: capacity and closure rules.

A trailhead caps how many parties may start the same day and cannot
close while parties are still out under its permits.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, vocab, zones
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import now_stamp
from ridgeward.validation import (
    optional_choice,
    optional_text,
    require_choice,
    require_code,
    require_int,
    require_text,
)

_TRAILHEAD_SELECT = (
    "SELECT t.*, z.code AS zone_code FROM trailheads t LEFT JOIN zones z ON z.id = t.zone_id "
)
_TRAILHEAD_FIELDS = ("id", "code", "zone_code", "name", "status", "capacity_parties", "notes")


_TRAILHEAD_SELECT = (
    "SELECT t.*, z.code AS zone_code FROM trailheads t LEFT JOIN zones z ON z.id = t.zone_id "
)

_TRAILHEAD_FIELDS = (
    "id",
    "code",
    "zone_code",
    "name",
    "status",
    "capacity_parties",
    "notes",
)


def get_trailhead(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn,
        _TRAILHEAD_SELECT + "WHERE t.code = ?",
        code,
        "trailhead",
        "trailhead_not_found",
    )
    return records.row_dict(row, _TRAILHEAD_FIELDS)


def create_trailhead(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    zone_code: str | None = None,
    capacity_parties: int = 20,
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "trailhead code")
    clean_name = require_text(name, "name", max_length=160)
    clean_capacity = require_int(capacity_parties, "capacity_parties", minimum=1, maximum=500)
    clean_notes = optional_text(notes, "notes")
    stamp = now_stamp()
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code) if zone_code else None
        records.ensure_code_available(
            store.conn,
            "trailheads",
            clean_code,
            label="trailhead",
            error_code="duplicate_trailhead_code",
        )
        new_id = records.insert(
            store.conn,
            "INSERT INTO trailheads(code, zone_id, name, status, capacity_parties, "
            "notes, created_at, updated_at) VALUES (?, ?, ?, 'open', ?, ?, ?, ?)",
            (clean_code, zone_pk, clean_name, clean_capacity, clean_notes, stamp, stamp),
        )
        store.audit(actor, "create", "trailhead", new_id, {"code": clean_code})
    return get_trailhead(store.conn, clean_code)


def set_trailhead_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = require_choice(status, "status", vocab.TRAILHEAD_STATUSES)
    with store.write_transaction():
        trailhead = get_trailhead(store.conn, code)
        if trailhead["status"] == clean_status:
            raise ValidationError(
                f"trailhead {trailhead['code']} is already {clean_status}",
                code="no_changes",
            )
        if clean_status == "closed":
            out = store.conn.execute(
                "SELECT COUNT(*) AS n FROM backcountry_permits WHERE trailhead_id = ? "
                "AND status IN ('issued', 'active', 'overdue')",
                (trailhead["id"],),
            ).fetchone()
            if int(out["n"]) > 0:
                raise ConflictError(
                    f"trailhead {trailhead['code']} has {out['n']} party(ies) still "
                    "out; account for them before closing",
                    code="trailhead_parties_out",
                )
        store.conn.execute(
            "UPDATE trailheads SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, now_stamp(), trailhead["id"]),
        )
        store.audit(
            actor,
            "status",
            "trailhead",
            records.record_id(trailhead),
            {"code": trailhead["code"], "to": clean_status},
        )
    return get_trailhead(store.conn, code)


def list_trailheads(
    conn: sqlite3.Connection, *, status: str | None = None
) -> list[dict[str, object]]:
    clean_status = optional_choice(status, "status", vocab.TRAILHEAD_STATUSES)
    return records.list_rows(
        conn,
        _TRAILHEAD_SELECT + "WHERE (? IS NULL OR t.status = ?) ORDER BY t.code",
        (clean_status, clean_status),
        _TRAILHEAD_FIELDS,
    )
