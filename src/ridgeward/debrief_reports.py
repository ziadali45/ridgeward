"""Debrief reporting: programme summary, coverage, facilitator load.

The summary answers how the debrief programme is doing overall.
Coverage answers the sharper question -- which resolved incidents in
a window still have no closed debrief -- and exits negative while
any are missing, so a scheduler can alert on it. Facilitator load
shows who is carrying the review work, open debriefs first.
"""

from __future__ import annotations

from datetime import timedelta

from ridgeward import (
    debrief_action_reviews,
    debrief_lessons,
    records,
    timeutil,
    vocab_debrief,
)
from ridgeward.errors import ValidationError


def _counts(conn: records.Connection, sql: str, vocab: tuple[str, ...]) -> dict[str, int]:
    found = dict.fromkeys(vocab, 0)
    for row in conn.execute(sql).fetchall():
        found[str(row["bucket"])] = int(row["n"])
    return found


def summary(conn: records.Connection, *, as_of: str | None = None) -> dict[str, object]:
    when = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    by_status = _counts(
        conn,
        "SELECT status AS bucket, COUNT(*) AS n FROM debriefs GROUP BY status",
        vocab_debrief.DEBRIEF_STATUSES,
    )
    actions_by_status = _counts(
        conn,
        "SELECT status AS bucket, COUNT(*) AS n FROM debrief_actions GROUP BY status",
        vocab_debrief.ACTION_STATUSES,
    )
    lessons = debrief_lessons.lesson_summary(conn)
    overdue = debrief_action_reviews.overdue_actions(conn, as_of=timeutil.format_date(when))
    scheduled_overdue = conn.execute(
        "SELECT COUNT(*) AS n FROM debriefs WHERE status = 'scheduled' AND date(scheduled_at) < ?",
        (timeutil.format_date(when),),
    ).fetchone()
    attendance = conn.execute(
        "SELECT COUNT(*) AS seated, COALESCE(SUM(attended), 0) AS present FROM debrief_attendees"
    ).fetchone()
    return {
        "as_of": timeutil.format_date(when),
        "debriefs_total": sum(by_status.values()),
        "debriefs_by_status": by_status,
        "scheduled_overdue": int(scheduled_overdue["n"]),
        "attendees_seated": int(attendance["seated"]),
        "attendees_present": int(attendance["present"]),
        "lessons_total": lessons["total"],
        "lessons_by_category": lessons["by_category"],
        "lessons_by_severity": lessons["by_severity"],
        "actions_total": sum(actions_by_status.values()),
        "actions_by_status": actions_by_status,
        "overdue_actions": overdue["overdue_count"],
        "at_risk_actions": overdue["at_risk_count"],
        "action_aging": overdue["aging"],
    }


def coverage(
    conn: records.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    end = timeutil.parse_date(to_on, "to_on") if to_on else timeutil.today_utc()
    start = (
        timeutil.parse_date(from_on, "from_on")
        if from_on
        else end - timedelta(days=vocab_debrief.COVERAGE_DEFAULT_DAYS)
    )
    if start > end:
        raise ValidationError(
            f"from_on {timeutil.format_date(start)} is after to_on {timeutil.format_date(end)}",
            code="invalid_window",
        )
    rows = conn.execute(
        "SELECT i.code AS incident_code, i.severity AS incident_severity, "
        "i.resolved_at, d.code AS debrief_code, d.status AS debrief_status "
        "FROM incidents i "
        "LEFT JOIN debriefs d ON d.incident_id = i.id AND d.status != 'cancelled' "
        "WHERE i.status = 'resolved' AND date(i.resolved_at) BETWEEN ? AND ? "
        "ORDER BY i.resolved_at, i.code",
        (timeutil.format_date(start), timeutil.format_date(end)),
    ).fetchall()
    fields = ("incident_code", "incident_severity", "resolved_at", "debrief_code", "debrief_status")
    incidents = [records.row_dict(row, fields) for row in rows]
    missing = [entry for entry in incidents if entry["debrief_status"] != "closed"]
    covered = len(incidents) - len(missing)
    percent = round(100.0 * covered / len(incidents), 1) if incidents else 100.0
    return {
        "from_on": timeutil.format_date(start),
        "to_on": timeutil.format_date(end),
        "resolved_incidents": len(incidents),
        "covered": covered,
        "missing_count": len(missing),
        "coverage_percent": percent,
        "missing": missing,
    }


def facilitator_load(conn: records.Connection) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT f.code AS facilitator_code, f.name AS facilitator_name, "
        "SUM(CASE WHEN d.status = 'scheduled' THEN 1 ELSE 0 END) AS scheduled_count, "
        "SUM(CASE WHEN d.status = 'held' THEN 1 ELSE 0 END) AS held_count, "
        "SUM(CASE WHEN d.status = 'closed' THEN 1 ELSE 0 END) AS closed_count, "
        "SUM(CASE WHEN d.status = 'cancelled' THEN 1 ELSE 0 END) AS cancelled_count, "
        "COUNT(DISTINCT d.incident_id) AS incidents_reviewed "
        "FROM debriefs d JOIN members f ON f.id = d.facilitator_id "
        "GROUP BY f.code, f.name"
    ).fetchall()
    load = [
        records.row_dict(
            row,
            (
                "facilitator_code",
                "facilitator_name",
                "scheduled_count",
                "held_count",
                "closed_count",
                "cancelled_count",
                "incidents_reviewed",
            ),
        )
        for row in rows
    ]
    for entry in load:
        entry["open_count"] = int(str(entry["scheduled_count"])) + int(str(entry["held_count"]))
        entry["total_count"] = (
            int(str(entry["open_count"]))
            + int(str(entry["closed_count"]))
            + int(str(entry["cancelled_count"]))
        )
    load.sort(key=lambda entry: (-int(str(entry["open_count"])), str(entry["facilitator_code"])))
    return load
