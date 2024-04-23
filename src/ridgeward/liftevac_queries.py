"""Lift evacuation read side: event lookup, listing, and summary.

Split from liftevac: the chair-accounting writes (start,
record batch, advance) stay there and read back through
get_event here, so progress is computed in one place.
"""

from __future__ import annotations

from ridgeward import records, validation, vocab

EVENT_SELECT = (
    "SELECT e.*, p.code AS plan_code, p.chair_count, p.seats_per_chair, "
    "z.code AS zone_code, lead.code AS lead_member_code, i.code AS incident_code "
    "FROM evacuation_events e JOIN evacuation_plans p ON p.id = e.plan_id "
    "JOIN zones z ON z.id = p.zone_id JOIN members lead ON lead.id = e.lead_member_id "
    "LEFT JOIN incidents i ON i.id = e.incident_id "
)


def event_dict(row: records.Row) -> dict[str, object]:
    fields = (
        "id",
        "code",
        "plan_code",
        "zone_code",
        "incident_code",
        "lead_member_code",
        "status",
        "started_at",
        "completed_at",
        "chair_count",
        "seats_per_chair",
        "chairs_cleared",
        "evacuees_lowered",
        "notes",
    )
    result = records.row_dict(row, fields)
    total = int(str(result["chair_count"]))
    cleared = int(str(result["chairs_cleared"]))
    result["chairs_remaining"] = total - cleared
    result["progress_percent"] = round(100.0 * cleared / total, 1) if total else 100.0
    result["max_evacuees"] = total * int(str(result["seats_per_chair"]))
    return result


def get_event(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, EVENT_SELECT + "WHERE e.code = ?", code, "evacuation event", "evac_event_not_found"
    )
    return event_dict(row)


def list_events(conn: records.Connection, *, status: str | None = None) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.EVAC_EVENT_STATUSES)
    rows = conn.execute(
        EVENT_SELECT + "WHERE (? IS NULL OR e.status = ?) ORDER BY e.started_at, e.code",
        (clean_status, clean_status),
    ).fetchall()
    return [event_dict(row) for row in rows]


def evac_summary(conn: records.Connection) -> dict[str, object]:
    by_status = conn.execute(
        "SELECT status, COUNT(*) AS n FROM evacuation_events GROUP BY status ORDER BY status"
    ).fetchall()
    totals = conn.execute(
        "SELECT COALESCE(SUM(evacuees_lowered), 0) AS evacuees, "
        "COALESCE(SUM(chairs_cleared), 0) AS chairs FROM evacuation_events"
    ).fetchone()
    return {
        "events_by_status": {row["status"]: row["n"] for row in by_status},
        "total_evacuees_lowered": totals["evacuees"],
        "total_chairs_cleared": totals["chairs"],
    }
