"""Debrief action ageing and lesson linkage reports.

Ageing buckets open actions by how long they have waited past
due; linkage states which lessons carry actions and which
stand alone. Summary, coverage, and facilitator load stay in
debrief_reports."""

from __future__ import annotations

from ridgeward import (
    records,
    timeutil,
    vocab_debrief,
)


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
