"""Lift operations analytics: where downtime and risk concentrate.

Read-only derivations over holds, defects, checks, inspections, and
operating days. Minutes are exact; shares are hundredths of a
percent through the shared half-up rule.
"""

from __future__ import annotations

import sqlite3

from ridgeward import ops_analytics_common as oc

_HOLD_MINUTES = "CAST((julianday(h.ended_at) - julianday(h.started_at)) * 1440 AS INTEGER)"


def lift_downtime_pareto(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Ended-hold minutes by reason, ranked, with cumulative share.

    The Pareto question -- which few causes own the lost time -- is
    answered exactly: each reason carries its share and the running
    cumulative share, and ``attention`` fires when one reason alone
    owns at least half of all downtime in the window.
    """
    start, end = oc.window(from_on, to_on)
    rows = conn.execute(
        f"SELECT h.reason AS reason, COUNT(*) AS holds, "
        f"COUNT(DISTINCT h.lift_id) AS lifts_affected, "
        f"SUM({_HOLD_MINUTES}) AS minutes FROM lift_holds h "
        "WHERE h.ended_at IS NOT NULL "
        "AND (? IS NULL OR date(h.started_at) >= ?) "
        "AND (? IS NULL OR date(h.started_at) <= ?) "
        "GROUP BY h.reason ORDER BY minutes DESC, h.reason",
        (oc.stamp(start), oc.stamp(start), oc.stamp(end), oc.stamp(end)),
    ).fetchall()
    total = sum(int(row["minutes"]) for row in rows)
    reasons: list[dict[str, object]] = []
    running = 0
    for row in rows:
        minutes = int(row["minutes"])
        running += minutes
        reasons.append(
            {
                "reason": str(row["reason"]),
                "holds": int(row["holds"]),
                "lifts_affected": int(row["lifts_affected"]),
                "minutes": minutes,
                "share_pct_x100": oc.pct_x100(minutes, total),
                "cumulative_pct_x100": oc.pct_x100(running, total),
            }
        )
    top_share = reasons[0]["share_pct_x100"] if reasons else None
    return {
        "from_on": oc.stamp(start),
        "to_on": oc.stamp(end),
        "total_downtime_minutes": total,
        "reasons": reasons,
        "attention": 1 if isinstance(top_share, int) and top_share >= 5000 else 0,
    }
