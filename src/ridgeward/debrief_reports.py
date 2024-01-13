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


def action_ageing(conn: records.Connection, *, as_of: str | None = None) -> dict[str, object]:
    """Action ageing by priority, plus on-time completion record.

    Open and in-progress actions bucket by days overdue (not yet
    due, 1-7, 8-30, 31-90, 91+); every priority row is present
    even when empty, so a clean critical row is visible proof,
    not an absence. Completion quality is exact: done on or
    before ``due_on`` is on time, shares in hundredths of a
    percent. Answers negative while any high or critical action
    is overdue.
    """
    when = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    rows = conn.execute(
        "SELECT code, priority, status, due_on, completed_on FROM debrief_actions "
        "ORDER BY due_on, code"
    ).fetchall()
    bucket_names = ("not_due", "1_to_7", "8_to_30", "31_to_90", "91_plus")
    by_priority: dict[str, dict[str, int]] = {
        priority: dict.fromkeys(bucket_names, 0) for priority in vocab_debrief.ACTION_PRIORITIES
    }
    overdue_days: list[int] = []
    urgent_overdue = 0
    done = on_time = late = dropped = 0
    late_days_total = 0
    oldest: dict[str, object] | None = None
    for row in rows:
        due = timeutil.parse_stored_date(str(row["due_on"]))
        if row["status"] in vocab_debrief.ACTION_OPEN_STATUSES:
            days = (when - due).days
            bucket = (
                "not_due"
                if days <= 0
                else "1_to_7"
                if days <= 7
                else "8_to_30"
                if days <= 30
                else "31_to_90"
                if days <= 90
                else "91_plus"
            )
            by_priority[str(row["priority"])][bucket] += 1
            if days > 0:
                overdue_days.append(days)
                if row["priority"] in ("high", "critical"):
                    urgent_overdue += 1
                if oldest is None or days > int(str(oldest["days_overdue"])):
                    oldest = {
                        "action_code": row["code"],
                        "priority": row["priority"],
                        "due_on": row["due_on"],
                        "days_overdue": days,
                    }
        elif row["status"] == "done":
            done += 1
            completed = (
                timeutil.parse_stored_date(str(row["completed_on"])) if row["completed_on"] else due
            )
            if completed <= due:
                on_time += 1
            else:
                late += 1
                late_days_total += (completed - due).days
        elif row["status"] == "dropped":
            dropped += 1
    overdue_days.sort()
    return {
        "as_of": timeutil.format_date(when),
        "by_priority": by_priority,
        "open_actions": sum(sum(row.values()) for row in by_priority.values()),
        "overdue_actions": len(overdue_days),
        "urgent_overdue_count": urgent_overdue,
        "median_days_overdue": overdue_days[(len(overdue_days) - 1) // 2] if overdue_days else None,
        "oldest_overdue": oldest,
        "done": done,
        "done_on_time": on_time,
        "done_late": late,
        "dropped": dropped,
        "on_time_pct_x100": round(10000 * on_time / done) if done else 0,
        "avg_late_days_x100": round(100 * late_days_total / late) if late else None,
    }


def lesson_linkage(conn: records.Connection) -> dict[str, object]:
    """Whether lessons actually produced follow-up actions.

    A lesson is linked when at least one action names it. The
    report breaks linkage down by category and severity, lists
    repeat categories (lessons in the same category from at least
    two debriefs -- the organisation keeps relearning it), and
    names unlinked major/critical lessons. Answers negative
    while any major or critical lesson has no action.
    """
    rows = conn.execute(
        "SELECT l.id, l.category, l.severity, l.text, d.code AS debrief_code, "
        "i.code AS incident_code, i.severity AS incident_severity, "
        "(SELECT COUNT(*) FROM debrief_actions a WHERE a.lesson_id = l.id) AS actions "
        "FROM debrief_lessons l JOIN debriefs d ON d.id = l.debrief_id "
        "JOIN incidents i ON i.id = d.incident_id ORDER BY l.id"
    ).fetchall()
    by_category: dict[str, dict[str, int]] = {
        category: {"lessons": 0, "linked": 0, "actions": 0}
        for category in vocab_debrief.LESSON_CATEGORIES
    }
    by_severity: dict[str, dict[str, int]] = {
        severity: {"lessons": 0, "linked": 0} for severity in vocab_debrief.LESSON_SEVERITIES
    }
    debriefs_by_category: dict[str, set[str]] = {}
    unlinked_serious: list[dict[str, object]] = []
    linked = 0
    for row in rows:
        actions = int(row["actions"])
        is_linked = actions > 0
        linked += 1 if is_linked else 0
        category = by_category[str(row["category"])]
        category["lessons"] += 1
        category["linked"] += 1 if is_linked else 0
        category["actions"] += actions
        severity = by_severity[str(row["severity"])]
        severity["lessons"] += 1
        severity["linked"] += 1 if is_linked else 0
        debriefs_by_category.setdefault(str(row["category"]), set()).add(str(row["debrief_code"]))
        if not is_linked and row["severity"] in ("major", "critical"):
            unlinked_serious.append(
                {
                    "lesson_id": int(row["id"]),
                    "category": row["category"],
                    "severity": row["severity"],
                    "debrief_code": row["debrief_code"],
                    "incident_code": row["incident_code"],
                    "incident_severity": row["incident_severity"],
                    "text": row["text"],
                }
            )
    total = len(rows)
    return {
        "lessons": total,
        "linked_lessons": linked,
        "unlinked_lessons": total - linked,
        "linked_pct_x100": round(10000 * linked / total) if total else 0,
        "by_category": by_category,
        "by_severity": by_severity,
        "repeat_categories": sorted(
            category for category, debriefs in debriefs_by_category.items() if len(debriefs) >= 2
        ),
        "unlinked_serious_count": len(unlinked_serious),
        "unlinked_serious": unlinked_serious,
    }
