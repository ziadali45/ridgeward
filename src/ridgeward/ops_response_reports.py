"""Response analytics: K9, radio, volunteers, mutual aid, evacuation.

The capabilities that only matter on the worst day, measured on
ordinary ones: training consistency, channel health, volunteer
retention, aid lead times, and evacuation pace.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta
from statistics import median

from ridgeward import ops_analytics_common as oc


def k9_training_consistency(
    conn: sqlite3.Connection, *, as_of: str | None = None, days: int | None = None
) -> dict[str, object]:
    """Training minutes, pass rate, and recency per operational dog.

    The weekly target is 180 minutes; over ``days`` the pro-rata
    target scales exactly. An operational dog under target, or
    with no session in the window at all, needs attention --
    readiness decays quietly between deployments.
    """
    day = oc.as_of_day(as_of)
    span = oc.bounded(days, "days", default=28, minimum=7, maximum=180)
    since = day - timedelta(days=span - 1)
    target = 180 * span // 7
    rows = conn.execute(
        "SELECT d.code AS dog_code, d.status, COUNT(t.id) AS sessions, "
        "COALESCE(SUM(t.duration_minutes), 0) AS minutes, "
        "COALESCE(SUM(t.result = 'pass'), 0) AS passes, "
        "(SELECT MAX(t2.on_date) FROM k9_training_sessions t2 "
        "WHERE t2.dog_id = d.id) AS last_session_on "
        "FROM k9_dogs d LEFT JOIN k9_training_sessions t ON t.dog_id = d.id "
        "AND t.on_date BETWEEN ? AND ? "
        "WHERE d.status != 'retired' GROUP BY d.id ORDER BY d.code",
        (since.isoformat(), day.isoformat()),
    ).fetchall()
    dogs: list[dict[str, object]] = []
    attention = 0
    for row in rows:
        sessions, minutes = int(row["sessions"]), int(row["minutes"])
        last = row["last_session_on"]
        flagged = row["status"] == "operational" and minutes < target
        attention += 1 if flagged else 0
        dogs.append(
            {
                "dog_code": str(row["dog_code"]),
                "status": str(row["status"]),
                "sessions": sessions,
                "minutes": minutes,
                "target_minutes": target,
                "pass_rate_pct_x100": oc.pct_x100(int(row["passes"]), sessions),
                "last_session_on": last,
                "days_since_last": (day - date.fromisoformat(str(last))).days if last else None,
                "needs_attention": flagged,
            }
        )
    return {"as_of": day.isoformat(), "days": span, "dogs": dogs, "attention": attention}


def radio_channel_health(
    conn: sqlite3.Connection, *, as_of: str | None = None, stale_hours: int | None = None
) -> dict[str, object]:
    """Check quality and recency per active radio channel.

    A channel is only as good as its last check: clear rate over
    the window, the latest result, and hours since that check.
    ``attention`` counts active channels whose latest check was
    unreachable or older than ``stale_hours`` (never checked
    counts as stale).
    """
    day = oc.as_of_day(as_of)
    stale = oc.bounded(stale_hours, "stale_hours", default=24, minimum=1, maximum=720)
    rows = conn.execute(
        "SELECT c.code AS channel_code, c.purpose, c.status, "
        "COUNT(k.id) AS checks, COALESCE(SUM(k.result = 'clear'), 0) AS clear_checks, "
        "COALESCE(SUM(k.result = 'weak'), 0) AS weak_checks, "
        "COALESCE(SUM(k.result = 'unreachable'), 0) AS unreachable_checks, "
        "(SELECT k2.result FROM radio_checks k2 WHERE k2.channel_id = c.id "
        "ORDER BY k2.checked_at DESC, k2.id DESC LIMIT 1) AS last_result, "
        "(SELECT MAX(k3.checked_at) FROM radio_checks k3 "
        "WHERE k3.channel_id = c.id) AS last_checked_at, "
        "(SELECT COUNT(*) FROM radio_log l WHERE l.channel_id = c.id "
        "AND l.kind = 'emergency') AS emergency_messages "
        "FROM radio_channels c LEFT JOIN radio_checks k ON k.channel_id = c.id "
        "WHERE c.status != 'retired' GROUP BY c.id ORDER BY c.code"
    ).fetchall()
    channels: list[dict[str, object]] = []
    attention = 0
    for row in rows:
        last = row["last_checked_at"]
        hours_since: int | None = None
        if last:
            checked_day = date.fromisoformat(str(last)[:10])
            hours_since = (day - checked_day).days * 24
        flagged = row["status"] == "active" and (
            row["last_result"] == "unreachable" or hours_since is None or hours_since > stale
        )
        attention += 1 if flagged else 0
        channels.append(
            {
                "channel_code": str(row["channel_code"]),
                "purpose": str(row["purpose"]),
                "status": str(row["status"]),
                "checks": int(row["checks"]),
                "clear_rate_pct_x100": oc.pct_x100(int(row["clear_checks"]), int(row["checks"])),
                "weak_checks": int(row["weak_checks"]),
                "unreachable_checks": int(row["unreachable_checks"]),
                "last_result": row["last_result"],
                "last_checked_at": last,
                "emergency_messages": int(row["emergency_messages"]),
                "needs_attention": flagged,
            }
        )
    return {
        "as_of": day.isoformat(),
        "stale_hours": stale,
        "channels": channels,
        "attention": attention,
    }


def volunteer_retention(
    conn: sqlite3.Connection, *, as_of: str | None = None, quiet_days: int | None = None
) -> dict[str, object]:
    """Volunteer hours, onboarding completeness, and quiet attrition.

    An active volunteer with no hours in ``quiet_days`` is drifting
    away; an active volunteer missing orientation or waiver is a
    compliance gap. Both need attention, counted once each, with
    median lifetime hours showing what a typical volunteer gives.
    """
    day = oc.as_of_day(as_of)
    quiet = oc.bounded(quiet_days, "quiet_days", default=90, minimum=7, maximum=730)
    rows = conn.execute(
        "SELECT v.code AS volunteer_code, v.status, v.orientation_on, v.waiver_on, "
        "(SELECT COALESCE(SUM(h.minutes), 0) FROM volunteer_hours h "
        "WHERE h.volunteer_id = v.id) AS total_minutes, "
        "(SELECT MAX(h.worked_on) FROM volunteer_hours h "
        "WHERE h.volunteer_id = v.id) AS last_worked_on "
        "FROM volunteers v ORDER BY v.code"
    ).fetchall()
    volunteers: list[dict[str, object]] = []
    attention = 0
    active_minutes: list[int] = []
    for row in rows:
        last = row["last_worked_on"]
        quiet_for = (day - date.fromisoformat(str(last))).days if last else None
        incomplete = row["orientation_on"] is None or row["waiver_on"] is None
        flagged = row["status"] == "active" and (
            incomplete or quiet_for is None or quiet_for >= quiet
        )
        attention += 1 if flagged else 0
        if row["status"] == "active":
            active_minutes.append(int(row["total_minutes"]))
        volunteers.append(
            {
                "volunteer_code": str(row["volunteer_code"]),
                "status": str(row["status"]),
                "total_minutes": int(row["total_minutes"]),
                "last_worked_on": last,
                "quiet_days": quiet_for,
                "onboarding_complete": not incomplete,
                "needs_attention": flagged,
            }
        )
    return {
        "as_of": day.isoformat(),
        "quiet_threshold_days": quiet,
        "volunteers": volunteers,
        "active_volunteers": len(active_minutes),
        "median_active_minutes": int(median(active_minutes)) if active_minutes else None,
        "attention": attention,
    }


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
    bounds = (oc.stamp(start), oc.stamp(start), oc.stamp(end), oc.stamp(end))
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
    return {
        "from_on": oc.stamp(start),
        "to_on": oc.stamp(end),
        "events": events,
        "attention": attention,
    }
