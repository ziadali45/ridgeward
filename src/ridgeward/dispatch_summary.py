"""Dispatch summary: open work and response-time average.

The dispatch register assigns teams and drives each assignment
through its lifecycle; this module reads the whole board back
at a glance -- dispatches by status, how many are still open,
the mean minutes to reach the scene, and the mutual-aid
pipeline beside them.
"""

from __future__ import annotations

from ridgeward import records, vocab


def dispatch_summary(conn: records.Connection) -> dict[str, object]:
    """Open dispatches, mutual-aid pipeline, and response-time average."""
    by_status = conn.execute(
        "SELECT status, COUNT(*) AS n FROM dispatch_assignments GROUP BY status ORDER BY status"
    ).fetchall()
    response = conn.execute(
        "SELECT AVG((julianday(on_scene_at) - julianday(assigned_at)) * 24 * 60) "
        "AS avg_minutes, COUNT(on_scene_at) AS reached FROM dispatch_assignments "
        "WHERE on_scene_at IS NOT NULL"
    ).fetchone()
    mutual = conn.execute(
        "SELECT status, COUNT(*) AS n FROM mutual_aid_requests GROUP BY status ORDER BY status"
    ).fetchall()
    avg = response["avg_minutes"]
    return {
        "dispatches_by_status": {row["status"]: row["n"] for row in by_status},
        "open_dispatches": sum(
            int(row["n"]) for row in by_status if row["status"] in vocab.OPEN_DISPATCH_STATUSES
        ),
        "reached_on_scene": response["reached"],
        "avg_response_minutes": round(avg, 1) if avg is not None else None,
        "mutual_aid_by_status": {row["status"]: row["n"] for row in mutual},
    }
