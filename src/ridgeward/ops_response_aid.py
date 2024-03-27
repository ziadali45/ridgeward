"""Response reports: mutual aid lead times and evacuation performance.

Lead times state how long mutual aid took to arrive;
evacuation performance states completed evacuations against
their chair counts. K9, radio, and volunteer reports stay in
ops_response_reports."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from ridgeward import ops_analytics_common as oc


def mutual_aid_lead_times(
    conn: sqlite3.Connection, *, as_of: str | None = None
) -> dict[str, object]:
    """Mutual-aid requests by agency: lead time, outcomes, overdue need.

    Lead time is needed-by minus requested-at in exact minutes --
    how much warning the agency got. A request still open past its
    needed-by time is overdue, and ``attention`` counts those.
    """
    day = oc.as_of_day(as_of)
    rows = conn.execute(
        "SELECT agency, kind, status, requested_count, requested_at, needed_by "
        "FROM mutual_aid_requests ORDER BY agency, requested_at"
    ).fetchall()
    agencies: dict[str, dict[str, object]] = {}
    attention = 0
    for row in rows:
        entry = agencies.setdefault(
            str(row["agency"]),
            {
                "agency": str(row["agency"]),
                "requests": 0,
                "requested_people": 0,
                "lead_minutes_total": 0,
                "lead_samples": 0,
                "avg_lead_minutes_x100": None,
                "completed": 0,
                "declined": 0,
                "open": 0,
                "overdue_open": 0,
            },
        )
        entry["requests"] = int(str(entry["requests"])) + 1
        entry["requested_people"] = int(str(entry["requested_people"])) + int(
            row["requested_count"] or 0
        )
        if row["needed_by"]:
            lead = int(
                (
                    datetime.fromisoformat(str(row["needed_by"]))
                    - datetime.fromisoformat(str(row["requested_at"]))
                ).total_seconds()
                // 60
            )
            entry["lead_minutes_total"] = int(str(entry["lead_minutes_total"])) + lead
            entry["lead_samples"] = int(str(entry["lead_samples"])) + 1
            if (
                row["status"] in ("requested", "approved")
                and str(row["needed_by"])[:10] < day.isoformat()
            ):
                entry["overdue_open"] = int(str(entry["overdue_open"])) + 1
                attention += 1
        if row["status"] == "completed":
            entry["completed"] = int(str(entry["completed"])) + 1
        elif row["status"] == "declined":
            entry["declined"] = int(str(entry["declined"])) + 1
        elif row["status"] in ("requested", "approved", "arrived"):
            entry["open"] = int(str(entry["open"])) + 1
    result: list[dict[str, object]] = []
    for name in sorted(agencies):
        entry = agencies[name]
        entry["avg_lead_minutes_x100"] = oc.scaled_x100(
            int(str(entry.pop("lead_minutes_total"))),
            int(str(entry.pop("lead_samples"))),
        )
        result.append(entry)
    return {"as_of": day.isoformat(), "agencies": result, "attention": attention}


def evacuation_performance(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Evacuation pace: minutes per chair and evacuees per chair.

    Completed events price the drill: duration over chairs cleared
    and evacuees lowered per chair. An event still in progress
    from before the window's end is named, and ``attention``
    counts in-progress events older than a day at ``to_on``.
    """
    start, end = oc.window(from_on, to_on)
    bounds = oc.bounds(start, end)
    rows = conn.execute(
        "SELECT e.code AS event_code, e.status, e.started_at, e.completed_at, "
        "e.chairs_cleared, e.evacuees_lowered, p.chair_count, p.seats_per_chair, "
        "(SELECT COUNT(*) FROM evacuation_batches b WHERE b.event_id = e.id) "
        "AS batches FROM evacuation_events e "
        "JOIN evacuation_plans p ON p.id = e.plan_id "
        "WHERE (? IS NULL OR date(e.started_at) >= ?) "
        "AND (? IS NULL OR date(e.started_at) <= ?) ORDER BY e.started_at, e.code",
        bounds,
    ).fetchall()
    events: list[dict[str, object]] = []
    attention = 0
    horizon = end or date.today()
    for row in rows:
        started = datetime.fromisoformat(str(row["started_at"]))
        duration: int | None = None
        if row["completed_at"]:
            duration = int(
                (datetime.fromisoformat(str(row["completed_at"])) - started).total_seconds() // 60
            )
        elif row["status"] == "in_progress" and (horizon - started.date()).days >= 1:
            attention += 1
        chairs = int(row["chairs_cleared"] or 0)
        events.append(
            {
                "event_code": str(row["event_code"]),
                "status": str(row["status"]),
                "duration_minutes": duration,
                "chairs_cleared": chairs,
                "chair_count": int(row["chair_count"]),
                "evacuees_lowered": int(row["evacuees_lowered"] or 0),
                "batches": int(row["batches"]),
                "minutes_per_chair_x100": oc.scaled_x100(duration or 0, chairs)
                if duration is not None
                else None,
                "evacuees_per_chair_x100": oc.scaled_x100(
                    int(row["evacuees_lowered"] or 0), chairs
                ),
                "capacity_places": int(row["chair_count"]) * int(row["seats_per_chair"]),
            }
        )
    return oc.windowed(start, end, attention, events=events)
