"""Event results reporting by outcome.

Split from ``event_reports``, which keeps the summary,
entries, and revenue reports. Confirmed entries of a
running event still without a result count as attention,
so the desk sees unfinished timing in the exit code.
"""

from __future__ import annotations

import sqlite3

from ridgeward import event_register
from ridgeward import ticketing_common as tc
from ridgeward import vocab_events as vocab


def results_report(conn: sqlite3.Connection, *, event_code: str | None = None) -> dict[str, object]:
    """Outcomes per event; unresulted racers and protests surface."""
    event_pk = int(str(event_register.get_event(conn, event_code)["id"])) if event_code else None
    rows = conn.execute(
        "SELECT e.code AS event_code, e.status AS event_status, "
        "(SELECT COUNT(*) FROM event_entries en WHERE en.event_id = e.id "
        "AND en.status IN ('entered', 'checked_in')) AS confirmed, "
        "(SELECT COUNT(*) FROM event_results r WHERE r.event_id = e.id "
        "AND r.outcome = 'finished') AS finished, "
        "(SELECT COUNT(*) FROM event_results r WHERE r.event_id = e.id "
        "AND r.outcome = 'dnf') AS dnf, "
        "(SELECT COUNT(*) FROM event_results r WHERE r.event_id = e.id "
        "AND r.outcome = 'dq') AS dq, "
        "(SELECT COUNT(*) FROM event_results r WHERE r.event_id = e.id "
        "AND r.outcome = 'dns') AS dns, "
        "(SELECT MIN(r.finish_time_ms) FROM event_results r "
        "WHERE r.event_id = e.id AND r.outcome = 'finished') AS fastest_ms, "
        "(SELECT COALESCE(SUM(r.amendments), 0) FROM event_results r "
        "WHERE r.event_id = e.id) AS amendments, "
        "(SELECT COUNT(*) FROM event_protests pr WHERE pr.event_id = e.id "
        "AND pr.status = 'filed') AS open_protests "
        "FROM events e WHERE (? IS NULL OR e.id = ?) ORDER BY e.starts_at, e.code",
        (event_pk, event_pk),
    ).fetchall()
    events: list[dict[str, object]] = []
    for row in rows:
        resulted = sum(int(row[outcome]) for outcome in vocab.RESULT_OUTCOMES)
        confirmed = int(row["confirmed"])
        events.append(
            {
                "event_code": str(row["event_code"]),
                "event_status": str(row["event_status"]),
                "confirmed": confirmed,
                "finished": int(row["finished"]),
                "dnf": int(row["dnf"]),
                "dq": int(row["dq"]),
                "dns": int(row["dns"]),
                "resulted": resulted,
                "unresulted": confirmed - resulted,
                "fastest_ms": row["fastest_ms"],
                "amendments": int(row["amendments"]),
                "open_protests": int(row["open_protests"]),
            }
        )
    live = [event for event in events if event["event_status"] in ("running", "completed")]
    return {
        "event_code": event_code,
        "events": events,
        "finishers_total": sum(tc.num(event, "finished") for event in events),
        "attention": sum(
            tc.num(event, "unresulted") + tc.num(event, "open_protests") for event in live
        ),
    }
