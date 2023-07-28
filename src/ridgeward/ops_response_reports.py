"""Response analytics: K9, radio, volunteers, mutual aid, evacuation.

The capabilities that only matter on the worst day, measured on
ordinary ones: training consistency, channel health, volunteer
retention, aid lead times, and evacuation pace.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta
from statistics import median

from ridgeward import ops_analytics_common as oc


def k9_training_consistency(
    conn: sqlite3.Connection, *, as_of: str | None = None, days: int | None = None
) -> dict[str, object]:
    """Training minutes, pass rate, and recency per operational dog.

    The weekly target is 180 minutes; over ``days`` the pro-rata
    target scales exactly. An operational dog under target, or
    with no session in the window at all, needs attention --
    readiness decays quietly between deployments.
    """
    day = oc.as_of_day(as_of)
    span = oc.bounded(days, "days", default=28, minimum=7, maximum=180)
    since = day - timedelta(days=span - 1)
    target = 180 * span // 7
    rows = conn.execute(
        "SELECT d.code AS dog_code, d.status, COUNT(t.id) AS sessions, "
        "COALESCE(SUM(t.duration_minutes), 0) AS minutes, "
        "COALESCE(SUM(t.result = 'pass'), 0) AS passes, "
        "(SELECT MAX(t2.on_date) FROM k9_training_sessions t2 "
        "WHERE t2.dog_id = d.id) AS last_session_on "
        "FROM k9_dogs d LEFT JOIN k9_training_sessions t ON t.dog_id = d.id "
        "AND t.on_date BETWEEN ? AND ? "
        "WHERE d.status != 'retired' GROUP BY d.id ORDER BY d.code",
        (since.isoformat(), day.isoformat()),
    ).fetchall()
    dogs: list[dict[str, object]] = []
    attention = 0
    for row in rows:
        sessions, minutes = int(row["sessions"]), int(row["minutes"])
        last = row["last_session_on"]
        flagged = row["status"] == "operational" and minutes < target
        attention += 1 if flagged else 0
        dogs.append(
            {
                "dog_code": str(row["dog_code"]),
                "status": str(row["status"]),
                "sessions": sessions,
                "minutes": minutes,
                "target_minutes": target,
                "pass_rate_pct_x100": oc.pct_x100(int(row["passes"]), sessions),
                "last_session_on": last,
                "days_since_last": (day - date.fromisoformat(str(last))).days if last else None,
                "needs_attention": flagged,
            }
        )
    return {"as_of": day.isoformat(), "days": span, "dogs": dogs, "attention": attention}
