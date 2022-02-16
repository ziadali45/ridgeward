"""Audit trail: every mutation records who did it and what changed.

The actor is attribution, not authentication (see SECURITY.md). It is
required and non-blank for every write path.
"""

from __future__ import annotations

import json
import sqlite3

from ridgeward.timeutil import format_datetime, now_utc
from ridgeward.validation import require_actor


def record(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    entity: str,
    entity_id: int | None,
    detail: dict[str, object] | None = None,
) -> None:
    checked_actor = require_actor(actor)
    conn.execute(
        "INSERT INTO audit_log(at, actor, action, entity, entity_id, detail) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            format_datetime(now_utc()),
            checked_actor,
            action,
            entity,
            entity_id,
            json.dumps(detail or {}, sort_keys=True),
        ),
    )


def list_audit(
    conn: sqlite3.Connection,
    *,
    entity: str | None = None,
    limit: int = 50,
) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT id, at, actor, action, entity, entity_id, detail FROM audit_log "
        "WHERE (? IS NULL OR entity = ?) ORDER BY id DESC LIMIT ?",
        (entity, entity, limit),
    ).fetchall()
    return [
        {
            "id": row["id"],
            "at": row["at"],
            "actor": row["actor"],
            "action": row["action"],
            "entity": row["entity"],
            "entity_id": row["entity_id"],
            "detail": json.loads(row["detail"]),
        }
        for row in rows
    ]
