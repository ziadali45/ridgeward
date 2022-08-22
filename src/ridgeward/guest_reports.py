"""Guest-services reports: summary, SLA, retention, satisfaction.

The problem reports answer negative (exit 1) while anything needs
a human: feedback past a response or resolution deadline, stored
property past its retention date, and live accessibility requests
still waiting for a guide. Overdue spans are whole minutes and
whole hours; retention spans are whole days; satisfaction
averages are exact hundredths (``average_score_x100``), never
floats, so a 4.33 average reads 433.
"""

from __future__ import annotations

import sqlite3

from ridgeward import guest_common as gc
from ridgeward import snowmaking_common, terrain_common, timeutil, validation
from ridgeward import vocab_guest as vocab


def _count(conn: sqlite3.Connection, sql: str, values: tuple[object, ...] = ()) -> int:
    row = conn.execute(sql, values).fetchone()
    return int(row[0]) if row is not None else 0


def summary(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    """One-screen guest-services counts; attention drives exit 1."""
    moment = gc.as_of_datetime(as_of)
    stamp = timeutil.format_datetime(moment)
    today = timeutil.format_date(moment.date())
    overdue_feedback = _count(
        conn,
        "SELECT COUNT(*) FROM guest_feedback WHERE status != 'closed' "
        "AND ((responded_at IS NULL AND response_due_at < ?) OR resolution_due_at < ?)",
        (stamp, stamp),
    )
    retention_eligible = _count(
        conn,
        "SELECT COUNT(*) FROM guest_lost_items "
        "WHERE status = 'stored' AND retention_until <= ?",
        (today,),
    )
    unassigned_access = _count(
        conn,
        "SELECT COUNT(*) FROM guest_access_requests "
        "WHERE guide_member_id IS NULL AND status IN ('requested', 'assigned', 'confirmed') "
        "AND kind IN ('adaptive_lesson', 'guided_tour') AND ends_at >= ?",
        (stamp,),
    )
    return {
        "as_of": stamp,
        "lost_stored": _count(
            conn, "SELECT COUNT(*) FROM guest_lost_items WHERE status = 'stored'"
        ),
        "lost_claimed": _count(
            conn, "SELECT COUNT(*) FROM guest_lost_items WHERE status = 'claimed'"
        ),
        "lost_valuable_stored": _count(
            conn,
            "SELECT COUNT(*) FROM guest_lost_items WHERE status = 'stored' AND valuable = 1",
        ),
        "retention_eligible": retention_eligible,
        "feedback_open": _count(
            conn, "SELECT COUNT(*) FROM guest_feedback WHERE status != 'closed'"
        ),
        "feedback_escalated": _count(
            conn, "SELECT COUNT(*) FROM guest_feedback WHERE status = 'escalated'"
        ),
        "feedback_overdue": overdue_feedback,
        "access_live": _count(
            conn,
            "SELECT COUNT(*) FROM guest_access_requests "
            "WHERE status IN ('requested', 'assigned', 'confirmed')",
        ),
        "access_unassigned": unassigned_access,
        "groups_upcoming": _count(
            conn,
            "SELECT COUNT(*) FROM guest_groups "
            "WHERE status IN ('booked', 'confirmed') AND visit_on >= ?",
            (today,),
        ),
        "groups_upcoming_guests": _count(
            conn,
            "SELECT COALESCE(SUM(headcount), 0) FROM guest_groups "
            "WHERE status IN ('booked', 'confirmed') AND visit_on >= ?",
            (today,),
        ),
        "groups_upcoming_total_cents": _count(
            conn,
            "SELECT COALESCE(SUM(total_cents), 0) FROM guest_groups "
            "WHERE status IN ('booked', 'confirmed') AND visit_on >= ?",
            (today,),
        ),
        "attention": overdue_feedback + retention_eligible + unassigned_access,
    }


def sla_report(
    conn: sqlite3.Connection, *, as_of: str | None = None
) -> list[dict[str, object]]:
    """Unclosed feedback past a deadline, with exact overdue spans."""
    moment = gc.as_of_datetime(as_of)
    stamp = timeutil.format_datetime(moment)
    rows = conn.execute(
        "SELECT code, kind, category, severity, status, received_at, responded_at, "
        "response_due_at, resolution_due_at, escalation_level FROM guest_feedback "
        "WHERE status != 'closed' AND ((responded_at IS NULL AND response_due_at < ?) "
        "OR resolution_due_at < ?) ORDER BY resolution_due_at, code",
        (stamp, stamp),
    ).fetchall()
    report: list[dict[str, object]] = []
    for row in rows:
        response_minutes = (
            gc.overdue_minutes(str(row["response_due_at"]), moment)
            if row["responded_at"] is None
            else 0
        )
        resolution_minutes = gc.overdue_minutes(str(row["resolution_due_at"]), moment)
        breach = (
            "both"
            if response_minutes and resolution_minutes
            else "response"
            if response_minutes
            else "resolution"
        )
        report.append(
            {
                "code": row["code"],
                "kind": row["kind"],
                "category": row["category"],
                "severity": row["severity"],
                "status": row["status"],
                "received_at": row["received_at"],
                "response_due_at": row["response_due_at"],
                "resolution_due_at": row["resolution_due_at"],
                "escalation_level": row["escalation_level"],
                "breach": breach,
                "response_overdue_minutes": response_minutes,
                "response_overdue_hours": response_minutes // 60,
                "resolution_overdue_minutes": resolution_minutes,
                "resolution_overdue_hours": resolution_minutes // 60,
            }
        )
    return report


def retention_report(
    conn: sqlite3.Connection, *, as_of: str | None = None
) -> list[dict[str, object]]:
    """Stored property at or past retention, ready for disposal."""
    on = terrain_common.as_of_date(as_of)
    rows = conn.execute(
        "SELECT i.code, i.kind, z.code AS zone_code, i.found_at, i.storage_location, "
        "i.valuable, i.retention_days, i.retention_until "
        "FROM guest_lost_items i JOIN zones z ON z.id = i.zone_id "
        "WHERE i.status = 'stored' AND i.retention_until <= ? "
        "ORDER BY i.retention_until, i.code",
        (timeutil.format_date(on),),
    ).fetchall()
    return [
        {
            "code": row["code"],
            "kind": row["kind"],
            "zone_code": row["zone_code"],
            "found_at": row["found_at"],
            "storage_location": row["storage_location"],
            "valuable": bool(row["valuable"]),
            "retention_days": row["retention_days"],
            "retention_until": row["retention_until"],
            "days_past_retention": (on - gc.stored_date(row["retention_until"])).days,
        }
        for row in rows
    ]


def _average_x100(total: int, count: int) -> int | None:
    """A mean score in exact hundredths, rounded half up."""
    if count == 0:
        return None
    return snowmaking_common.ratio_round(total * 100, count)


def satisfaction_report(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
    category: str | None = None,
) -> dict[str, object]:
    """Closed-report satisfaction: distribution and exact averages."""
    start, end = snowmaking_common.date_range(from_on, to_on)
    clean_category = validation.optional_choice(
        category, "category", vocab.FEEDBACK_CATEGORIES
    )
    rows = conn.execute(
        "SELECT category, satisfaction_score FROM guest_feedback "
        "WHERE status = 'closed' AND (? IS NULL OR substr(closed_at, 1, 10) >= ?) "
        "AND (? IS NULL OR substr(closed_at, 1, 10) <= ?) "
        "AND (? IS NULL OR category = ?) ORDER BY category, code",
        (
            timeutil.format_date(start) if start else None,
            timeutil.format_date(start) if start else None,
            timeutil.format_date(end) if end else None,
            timeutil.format_date(end) if end else None,
            clean_category,
            clean_category,
        ),
    ).fetchall()
    scores = [int(row["satisfaction_score"]) for row in rows if row["satisfaction_score"]]
    distribution = {
        str(score): scores.count(score)
        for score in range(vocab.MIN_SATISFACTION_SCORE, vocab.MAX_SATISFACTION_SCORE + 1)
    }
    by_category: list[dict[str, object]] = []
    for name in sorted({str(row["category"]) for row in rows}):
        own = [
            int(row["satisfaction_score"])
            for row in rows
            if row["category"] == name and row["satisfaction_score"]
        ]
        by_category.append(
            {
                "category": name,
                "closed": sum(1 for row in rows if row["category"] == name),
                "scored": len(own),
                "average_score_x100": _average_x100(sum(own), len(own)),
            }
        )
    return {
        "from_on": timeutil.format_date(start) if start else None,
        "to_on": timeutil.format_date(end) if end else None,
        "closed": len(rows),
        "scored": len(scores),
        "unscored": len(rows) - len(scores),
        "average_score_x100": _average_x100(sum(scores), len(scores)),
        "distribution": distribution,
        "by_category": by_category,
    }
