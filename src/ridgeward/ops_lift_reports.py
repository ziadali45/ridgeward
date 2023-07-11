"""Lift operations analytics: where downtime and risk concentrate.

Read-only derivations over holds, defects, checks, inspections, and
operating days. Minutes are exact; shares are hundredths of a
percent through the shared half-up rule.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import ops_analytics_common as oc

_HOLD_MINUTES = "(CAST(strftime('%s', h.ended_at) AS INTEGER) - CAST(strftime('%s', h.started_at) AS INTEGER)) / 60"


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


def lift_defect_aging(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    """Open lift defects aged into buckets, split by severity.

    Age is whole days from the report date to ``as_of``. Defects
    dated after ``as_of`` are named separately instead of ageing
    negatively, and ``attention`` counts open defects older than
    thirty days -- the ones a weekly review should have caught.
    """
    day = oc.as_of_day(as_of)
    rows = conn.execute(
        "SELECT severity, reported_at FROM lift_defects WHERE status IN ('open', 'in_progress')"
    ).fetchall()
    buckets = {"0-7": 0, "8-30": 0, "31-90": 0, "91+": 0}
    by_severity: dict[str, int] = {}
    oldest = 0
    future = 0
    for row in rows:
        reported = date.fromisoformat(str(row["reported_at"])[:10])
        age = (day - reported).days
        if age < 0:
            future += 1
            continue
        by_severity[str(row["severity"])] = by_severity.get(str(row["severity"]), 0) + 1
        oldest = max(oldest, age)
        label = "0-7" if age <= 7 else "8-30" if age <= 30 else "31-90" if age <= 90 else "91+"
        buckets[label] += 1
    return {
        "as_of": day.isoformat(),
        "open_defects": sum(buckets.values()),
        "buckets": buckets,
        "by_severity": dict(sorted(by_severity.items())),
        "oldest_age_days": oldest if rows and sum(buckets.values()) else None,
        "future_dated": future,
        "attention": buckets["31-90"] + buckets["91+"],
    }


def lift_check_reliability(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Pre-operation check pass rates per lift over a window.

    A lift needs attention when its latest check in the window
    failed or its pass rate fell under ninety percent; lifts with
    no checks in the window are listed with a null rate rather than
    a flattering hundred.
    """
    start, end = oc.window(from_on, to_on)
    bounds = (oc.stamp(start), oc.stamp(start), oc.stamp(end), oc.stamp(end))
    rows = conn.execute(
        "SELECT l.code AS lift_code, COUNT(c.id) AS checks, "
        "COALESCE(SUM(c.result = 'pass'), 0) AS passes, "
        "COALESCE(SUM(c.critical_failures), 0) AS critical_failures, "
        "COALESCE(SUM(c.failed_items), 0) AS failed_items, "
        "(SELECT c2.result FROM lift_checks c2 WHERE c2.lift_id = l.id "
        "AND (? IS NULL OR date(c2.checked_at) >= ?) "
        "AND (? IS NULL OR date(c2.checked_at) <= ?) "
        "ORDER BY c2.checked_at DESC, c2.id DESC LIMIT 1) AS last_result "
        "FROM lifts l LEFT JOIN lift_checks c ON c.lift_id = l.id "
        "AND (? IS NULL OR date(c.checked_at) >= ?) "
        "AND (? IS NULL OR date(c.checked_at) <= ?) "
        "WHERE l.status != 'retired' GROUP BY l.id ORDER BY l.code",
        bounds + bounds,
    ).fetchall()
    lifts: list[dict[str, object]] = []
    attention = 0
    for row in rows:
        checks, passes = int(row["checks"]), int(row["passes"])
        rate = oc.pct_x100(passes, checks)
        flagged = row["last_result"] == "fail" or (rate is not None and rate < 9000)
        attention += 1 if flagged else 0
        lifts.append(
            {
                "lift_code": str(row["lift_code"]),
                "checks": checks,
                "passes": passes,
                "pass_rate_pct_x100": rate,
                "critical_failures": int(row["critical_failures"]),
                "failed_items": int(row["failed_items"]),
                "last_result": row["last_result"],
                "needs_attention": flagged,
            }
        )
    return {
        "from_on": oc.stamp(start),
        "to_on": oc.stamp(end),
        "lifts": lifts,
        "attention": attention,
    }


def lift_inspection_forecast(
    conn: sqlite3.Connection, *, as_of: str | None = None, within_days: int | None = None
) -> dict[str, object]:
    """Next inspection due per lift and kind, forecast by horizon.

    The latest inspection of each kind sets the due date; a kind
    never inspected is forecast as ``never`` rather than omitted,
    so a new lift cannot look compliant by absence. ``attention``
    counts overdue, never-inspected, and latest-failed entries.
    """
    day = oc.as_of_day(as_of)
    horizon = oc.bounded(within_days, "within_days", default=90, minimum=0, maximum=730)
    lifts = conn.execute(
        "SELECT id, code FROM lifts WHERE status != 'retired' ORDER BY code"
    ).fetchall()
    entries: list[dict[str, object]] = []
    attention = 0
    for lift in lifts:
        for kind in ("monthly", "annual"):
            latest = conn.execute(
                "SELECT result, next_due_on FROM lift_inspections "
                "WHERE lift_id = ? AND kind = ? "
                "ORDER BY inspected_on DESC, id DESC LIMIT 1",
                (int(lift["id"]), kind),
            ).fetchone()
            if latest is None:
                entries.append(
                    {
                        "lift_code": str(lift["code"]),
                        "kind": kind,
                        "state": "never",
                        "next_due_on": None,
                        "days_until_due": None,
                        "last_result": None,
                    }
                )
                attention += 1
                continue
            due = date.fromisoformat(str(latest["next_due_on"]))
            days = (due - day).days
            state = (
                "overdue"
                if days < 0
                else "due_7"
                if days <= 7
                else "due_30"
                if days <= 30
                else "due_90"
                if days <= 90
                else "beyond"
            )
            if days > horizon and state != "overdue":
                continue
            if state == "overdue" or latest["result"] == "fail":
                attention += 1
            entries.append(
                {
                    "lift_code": str(lift["code"]),
                    "kind": kind,
                    "state": state,
                    "next_due_on": due.isoformat(),
                    "days_until_due": days,
                    "last_result": str(latest["result"]),
                }
            )
    entries.sort(
        key=lambda e: (
            e["days_until_due"] is None,
            int(str(e["days_until_due"])) if e["days_until_due"] is not None else 0,
            str(e["lift_code"]),
            str(e["kind"]),
        )
    )
    return {
        "as_of": day.isoformat(),
        "within_days": horizon,
        "entries": entries,
        "attention": attention,
    }


def lift_capacity_exposure(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Rider places offered and lost, from capacity and exact minutes.

    Offered places are rated hourly capacity over running minutes;
    lost places are the same rate over ended-hold minutes. Both are
    scaled by one hundred so a partial hour never rounds a place
    away. ``attention`` counts lifts losing at least a tenth of
    their scheduled places to holds.
    """
    start, end = oc.window(from_on, to_on)
    bounds = (oc.stamp(start), oc.stamp(start), oc.stamp(end), oc.stamp(end))
    rows = conn.execute(
        "SELECT l.code AS lift_code, l.capacity_per_hour AS capacity, "
        "(SELECT COALESCE(SUM((CAST(strftime('%s', o.closed_at) AS INTEGER) "
        "- CAST(strftime('%s', o.opened_at) AS INTEGER)) / 60), 0) "
        "FROM lift_operations o WHERE o.lift_id = l.id "
        "AND o.status = 'closed' AND (? IS NULL OR date(o.opened_at) >= ?) "
        "AND (? IS NULL OR date(o.opened_at) <= ?)) AS operating_minutes, "
        f"(SELECT COALESCE(SUM({_HOLD_MINUTES}), 0) FROM lift_holds h "
        "WHERE h.lift_id = l.id AND h.ended_at IS NOT NULL "
        "AND (? IS NULL OR date(h.started_at) >= ?) "
        "AND (? IS NULL OR date(h.started_at) <= ?)) AS hold_minutes "
        "FROM lifts l WHERE l.status != 'retired' ORDER BY l.code",
        bounds + bounds,
    ).fetchall()
    lifts: list[dict[str, object]] = []
    attention = 0
    for row in rows:
        capacity = int(row["capacity"])
        operating, held = int(row["operating_minutes"]), int(row["hold_minutes"])
        running = max(operating - held, 0)
        lost_share = oc.pct_x100(held, operating)
        flagged = lost_share is not None and lost_share >= 1000
        attention += 1 if flagged else 0
        lifts.append(
            {
                "lift_code": str(row["lift_code"]),
                "capacity_per_hour": capacity,
                "operating_minutes": operating,
                "running_minutes": running,
                "hold_minutes": held,
                "offered_places_x100": oc.scaled_x100(capacity * running, 60),
                "lost_places_x100": oc.scaled_x100(capacity * held, 60),
                "lost_share_pct_x100": lost_share,
                "needs_attention": flagged,
            }
        )
    return {
        "from_on": oc.stamp(start),
        "to_on": oc.stamp(end),
        "lifts": lifts,
        "attention": attention,
    }
