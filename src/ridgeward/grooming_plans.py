"""Grooming plans and summary.

Split from ``grooming``: plan setting and the summary
roll-up; run creation and advance stay there."""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab, zones
from ridgeward.errors import ValidationError
from ridgeward.grooming import _PLAN_FIELDS
from ridgeward.store import Store


def set_plan(
    store: Store,
    actor: str,
    *,
    zone_code: str,
    weekday: str,
    target_time: str,
    pattern: str = "corduroy",
    priority: int = 3,
) -> dict[str, object]:
    clean_weekday = validation.require_choice(weekday, "weekday", vocab.WEEKDAYS)
    clean_pattern = validation.require_choice(pattern, "pattern", vocab.GROOMING_PATTERNS)
    clean_priority = validation.require_int(priority, "priority", minimum=1, maximum=5)
    clean_time = validation.require_text(target_time, "target_time", max_length=5)
    parts = clean_time.split(":")
    if (
        len(parts) != 2
        or not all(part.isdigit() and len(part) == 2 for part in parts)
        or int(parts[0]) > 23
        or int(parts[1]) > 59
    ):
        raise ValidationError(
            f"target_time must be HH:MM, got {target_time!r}", code="invalid_time"
        )
    with store.write_transaction():
        zone = zones.get_zone(store.conn, zone_code)
        store.insert_audited(
            actor,
            "grooming_plan",
            "zone",
            "INSERT INTO grooming_plans(zone_id, weekday, target_time, pattern, priority, "
            "active, created_at) VALUES (?, ?, ?, ?, ?, 1, ?) "
            "ON CONFLICT(zone_id, weekday) DO UPDATE SET target_time = excluded.target_time, "
            "pattern = excluded.pattern, priority = excluded.priority, active = 1",
            (
                zone["id"],
                clean_weekday,
                clean_time,
                clean_pattern,
                clean_priority,
                timeutil.now_stamp(),
            ),
            lambda new_id: {"zone": zone["code"], "weekday": clean_weekday, "plan_id": new_id},
            entity_id=records.record_id(zone),
        )
    row = store.conn.execute(
        "SELECT p.*, z.code AS zone_code FROM grooming_plans p "
        "JOIN zones z ON z.id = p.zone_id WHERE p.zone_id = ? AND p.weekday = ?",
        (zone["id"], clean_weekday),
    ).fetchone()
    return records.row_dict(row, _PLAN_FIELDS)


def list_plans(conn: records.Connection, *, weekday: str | None = None) -> list[dict[str, object]]:
    clean_weekday = validation.optional_choice(weekday, "weekday", vocab.WEEKDAYS)
    return records.list_rows(
        conn,
        "SELECT p.*, z.code AS zone_code FROM grooming_plans p "
        "JOIN zones z ON z.id = p.zone_id "
        "WHERE p.active = 1 AND (? IS NULL OR p.weekday = ?) "
        "ORDER BY p.priority, p.target_time, z.code",
        (clean_weekday, clean_weekday),
        _PLAN_FIELDS,
    )


def grooming_summary(conn: records.Connection) -> dict[str, object]:
    by_status = conn.execute(
        "SELECT status, COUNT(*) AS n FROM grooming_runs GROUP BY status"
    ).fetchall()
    totals = conn.execute(
        "SELECT COALESCE(SUM(pass_count), 0) AS passes, "
        "COALESCE(SUM(fuel_litres_tenths), 0) AS fuel FROM grooming_runs "
        "WHERE status = 'completed'"
    ).fetchone()
    ungroomed = conn.execute(
        "SELECT z.code FROM zones z WHERE z.kind = 'trail' AND z.status = 'open' "
        "AND NOT EXISTS (SELECT 1 FROM grooming_runs g WHERE g.zone_id = z.id "
        "AND g.status = 'completed' AND g.ended_at >= datetime('now', '-2 days')) "
        "ORDER BY z.code"
    ).fetchall()
    return {
        "runs_by_status": {row["status"]: row["n"] for row in by_status},
        "completed_passes": totals["passes"],
        "completed_fuel_litres_tenths": totals["fuel"],
        "open_trails_not_groomed_48h": [row["code"] for row in ungroomed],
    }
