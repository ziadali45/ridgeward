"""Commerce guest impact report.

Guest impact states how the commercial areas touched guests
over the window, in exact counts and cents. School and rental
yield stay in commerce_people."""

from __future__ import annotations

import sqlite3

from ridgeward import commerce_common as cc


def guest_impact(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Guest feedback, lost property, and group spend in a window.

    Feedback rows group by category on received day: response
    breaches count late first responses plus unanswered items
    past their deadline at the window end, satisfaction
    averages scored closures in hundredths. Lost items found
    in the window state recovery rate and value returned;
    group visits state spend per head. Any breach exits 1.
    """
    start, end = cc.window(from_on, to_on)
    anchor = f"{end}T23:59:59" if end else "9999-12-31T23:59:59"
    found = cc.query(
        conn,
        "SELECT category AS grp, COUNT(*) AS feedback, "
        "COALESCE(SUM(status = 'closed'), 0) AS closed, "
        "COALESCE(SUM(escalation_level > 0), 0) AS escalated, "
        "COALESCE(SUM(satisfaction_score IS NOT NULL), 0) AS scored, "
        "COALESCE(SUM(satisfaction_score), 0) AS satisfaction_total, "
        "COALESCE(SUM((responded_at IS NOT NULL AND responded_at > response_due_at) "
        "OR (responded_at IS NULL AND response_due_at < ?)), 0) AS response_breaches, "
        "COALESCE(SUM((closed_at IS NOT NULL AND closed_at > resolution_due_at) "
        "OR (closed_at IS NULL AND resolution_due_at < ?)), 0) AS resolution_breaches "
        "FROM guest_feedback "
        "WHERE (? IS NULL OR date(received_at) >= ?) "
        "AND (? IS NULL OR date(received_at) <= ?) "
        "GROUP BY category ORDER BY category",
        (anchor, anchor, start, start, end, end),
    )
    rows: list[dict[str, object]] = []
    for entry in found:
        feedback = int(entry["feedback"])
        scored = int(entry["scored"])
        rows.append(
            {
                "group": str(entry["grp"]),
                "feedback": feedback,
                "closed": int(entry["closed"]),
                "closure_bps": cc.bps(int(entry["closed"]), feedback),
                "escalated": int(entry["escalated"]),
                "escalation_bps": cc.bps(int(entry["escalated"]), feedback),
                "scored": scored,
                "satisfaction_x100": (
                    cc.per_unit(int(entry["satisfaction_total"]) * 100, scored) if scored else 0
                ),
                "response_breaches": int(entry["response_breaches"]),
                "resolution_breaches": int(entry["resolution_breaches"]),
            }
        )
    lost = cc.query(
        conn,
        "SELECT COUNT(*) AS found, "
        "COALESCE(SUM(status IN ('claimed', 'returned')), 0) AS recovered, "
        "COALESCE(SUM(status = 'disposed'), 0) AS disposed, "
        "COALESCE(SUM(estimated_value_cents), 0) AS found_value_cents, "
        "COALESCE(SUM(CASE WHEN status IN ('claimed', 'returned') "
        "THEN estimated_value_cents ELSE 0 END), 0) AS recovered_value_cents "
        "FROM guest_lost_items "
        "WHERE (? IS NULL OR date(found_at) >= ?) AND (? IS NULL OR date(found_at) <= ?)",
        (start, start, end, end),
    )[0]
    groups = cc.query(
        conn,
        "SELECT COUNT(*) AS visits, COALESCE(SUM(headcount), 0) AS headcount, "
        "COALESCE(SUM(total_cents), 0) AS total_cents, "
        "COALESCE(SUM(discount_cents), 0) AS discount_cents "
        "FROM guest_groups WHERE status != 'cancelled' "
        "AND (? IS NULL OR visit_on >= ?) AND (? IS NULL OR visit_on <= ?)",
        (start, start, end, end),
    )[0]
    breaches = sum(
        cc.num(row, "response_breaches") + cc.num(row, "resolution_breaches") for row in rows
    )
    return {
        "from_on": start,
        "to_on": end,
        "rows": rows,
        "totals": {
            "feedback": sum(cc.num(row, "feedback") for row in rows),
            "closed": sum(cc.num(row, "closed") for row in rows),
            "response_breaches": sum(cc.num(row, "response_breaches") for row in rows),
            "resolution_breaches": sum(cc.num(row, "resolution_breaches") for row in rows),
        },
        "lost_property": {
            "found": int(lost["found"]),
            "recovered": int(lost["recovered"]),
            "disposed": int(lost["disposed"]),
            "recovery_bps": cc.bps(int(lost["recovered"]), int(lost["found"])),
            "found_value_cents": int(lost["found_value_cents"]),
            "recovered_value_cents": int(lost["recovered_value_cents"]),
        },
        "group_visits": {
            "visits": int(groups["visits"]),
            "headcount": int(groups["headcount"]),
            "total_cents": int(groups["total_cents"]),
            "discount_cents": int(groups["discount_cents"]),
            "per_head_cents": cc.per_unit(int(groups["total_cents"]), int(groups["headcount"])),
        },
        "attention": breaches,
    }
