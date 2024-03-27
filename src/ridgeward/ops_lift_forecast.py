"""Lift inspection forecast and capacity exposure reports.

Split from ``ops_lift_reports``: forecast and exposure read
inspection and capacity registers; downtime, defect aging,
and check reliability stay there."""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import ops_analytics_common as oc
from ridgeward.ops_lift_reports import _HOLD_MINUTES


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
            state = oc.due_state(days)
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
    oc.sort_due(entries, "lift_code", "kind")
    return oc.dated(day, attention, within_days=horizon, entries=entries)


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
    bounds = oc.bounds(start, end)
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
    return oc.windowed(start, end, attention, lifts=lifts)
