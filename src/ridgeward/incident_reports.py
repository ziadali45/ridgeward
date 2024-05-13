"""Incident reports: timeline shape and ageing of open cases.

incidents drives the rescue state machine; this module reads
the case record back -- how timeline events distribute over a
window, and how long open incidents have been waiting by
severity -- so reporting arithmetic stays out of the lifecycle."""

from __future__ import annotations

from datetime import datetime

from ridgeward import records, timeutil, validation
from ridgeward.errors import ValidationError
from ridgeward.incident_activity import timeline
from ridgeward.incidents import _INCIDENT_SELECT, _incident_dict, get_incident


def timeline_summary(
    conn: records.Connection, code: str, *, gap_threshold_minutes: int = 60
) -> dict[str, object]:
    """Export-shaped timeline: exact offsets, gaps, and quiet periods.

    Offsets are whole minutes from ``reported_at`` (truncated toward
    zero for sub-minute stamps, never rounded up), so a reviewer can
    replay the incident without re-deriving times from raw stamps.
    A quiet period is a gap strictly over the threshold; the report
    answers negative while any exists.
    """
    threshold = validation.require_int(
        gap_threshold_minutes, "gap_threshold_minutes", minimum=1, maximum=10080
    )
    incident = get_incident(conn, code)
    reported = timeutil.parse_stored_datetime(str(incident["reported_at"]))
    events: list[dict[str, object]] = []
    by_kind: dict[str, int] = {}
    actors: set[str] = set()
    previous: datetime | None = None
    longest_gap = 0
    quiet_periods = 0
    for raw in timeline(conn, code):
        moment = timeutil.parse_stored_datetime(str(raw["at"]))
        gap = int((moment - previous).total_seconds() // 60) if previous else 0
        longest_gap = max(longest_gap, gap)
        quiet_periods += 1 if previous is not None and gap > threshold else 0
        by_kind[str(raw["kind"])] = by_kind.get(str(raw["kind"]), 0) + 1
        actors.add(str(raw["actor"]))
        events.append(
            {
                **raw,
                "minutes_from_report": int((moment - reported).total_seconds() // 60),
                "gap_from_previous_minutes": gap,
            }
        )
        previous = moment
    resolved = incident["resolved_at"]
    end = (
        timeutil.parse_stored_datetime(str(resolved))
        if resolved
        else (previous if previous is not None else reported)
    )
    return {
        "incident_code": incident["code"],
        "status": incident["status"],
        "severity": incident["severity"],
        "reported_at": incident["reported_at"],
        "resolved_at": resolved,
        "duration_minutes": int((end - reported).total_seconds() // 60),
        "event_count": len(events),
        "events_by_kind": dict(sorted(by_kind.items())),
        "actors": sorted(actors),
        "longest_gap_minutes": longest_gap,
        "gap_threshold_minutes": threshold,
        "quiet_periods": quiet_periods,
        "events": events,
    }


def incident_ageing(
    conn: records.Connection,
    *,
    as_of: str | None = None,
    stale_after_minutes: int = 240,
) -> dict[str, object]:
    """Open incidents by exact age, oldest first, with stale flagging.

    Age is whole minutes from ``reported_at`` to ``as_of``; an
    incident reported after ``as_of`` is refused rather than shown
    with a negative age, because that answer would be fiction.
    Buckets are under an hour, 1-4 hours, 4-24 hours, and over a
    day. Stale means age at or over the threshold (default 4h).
    """
    threshold = validation.require_int(
        stale_after_minutes, "stale_after_minutes", minimum=1, maximum=10080
    )
    moment = timeutil.parse_datetime(as_of, "as_of") if as_of else timeutil.now_utc()
    open_rows = conn.execute(
        _INCIDENT_SELECT
        + "WHERE i.status NOT IN ('resolved', 'cancelled') ORDER BY i.reported_at, i.code"
    ).fetchall()
    ageing: list[dict[str, object]] = []
    buckets = {"under_1h": 0, "1_to_4h": 0, "4_to_24h": 0, "over_24h": 0}
    by_severity: dict[str, int] = {}
    stale_count = 0
    for row in open_rows:
        entry = _incident_dict(row)
        reported = timeutil.parse_stored_datetime(str(entry["reported_at"]))
        if reported > moment:
            raise ValidationError(
                f"incident {entry['code']} was reported after as_of", code="date_before_report"
            )
        age = int((moment - reported).total_seconds() // 60)
        bucket = (
            "under_1h"
            if age < 60
            else "1_to_4h"
            if age < 240
            else "4_to_24h"
            if age < 1440
            else "over_24h"
        )
        buckets[bucket] += 1
        by_severity[str(entry["severity"])] = by_severity.get(str(entry["severity"]), 0) + 1
        stale = age >= threshold
        stale_count += 1 if stale else 0
        ageing.append(
            {
                "incident_code": entry["code"],
                "severity": entry["severity"],
                "status": entry["status"],
                "zone_code": entry["zone_code"],
                "lead_member_code": entry["lead_member_code"],
                "reported_at": entry["reported_at"],
                "age_minutes": age,
                "bucket": bucket,
                "stale": stale,
                "without_lead": entry["lead_member_code"] is None,
            }
        )
    ageing.sort(key=lambda item: (-int(str(item["age_minutes"])), str(item["incident_code"])))
    return {
        "as_of": timeutil.format_datetime(moment),
        "stale_after_minutes": threshold,
        "open_count": len(ageing),
        "stale_count": stale_count,
        "without_lead_count": sum(1 for item in ageing if item["without_lead"]),
        "buckets": buckets,
        "open_by_severity": dict(sorted(by_severity.items())),
        "oldest_age_minutes": ageing[0]["age_minutes"] if ageing else None,
        "incidents": ageing,
    }
