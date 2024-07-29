"""Guest satisfaction reporting in exact hundredths.

Split from ``guest_reports``, which keeps the summary, SLA,
and retention problem reports. Satisfaction averages are
exact hundredths (``average_score_x100``), never floats,
so a 4.33 average reads 433 in every consumer.
"""

from __future__ import annotations

import sqlite3

from ridgeward import snowmaking_common, timeutil, validation
from ridgeward import vocab_guest as vocab


def _average_x100(total: int, count: int) -> int | None:
    """A mean score in exact hundredths, rounded half up."""
    if count == 0:
        return None
    return snowmaking_common.ratio_round(total * 100, count)


def satisfaction_report(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None,
    category: str | None = None
) -> dict[str, object]:
    """Closed-report satisfaction: distribution and exact averages."""
    start, end = snowmaking_common.date_range(from_on, to_on)
    clean_category = validation.optional_choice(category, "category", vocab.FEEDBACK_CATEGORIES)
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
