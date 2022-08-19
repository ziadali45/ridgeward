"""Event reports: summary, entries, results, and revenue.

Every figure is an exact integer (cents, entries, milliseconds)
from batch aggregates. Problem reports answer negative through an
``attention`` count: open protests, confirmed entries of a running
event still without a result, and a waitlist that could not be
promoted are things the desk should see in the exit code, while
revenue always answers plainly.
"""

from __future__ import annotations

import sqlite3

from ridgeward import event_register, snowmaking_common, terrain_common, timeutil, validation
from ridgeward import ticketing_common as tc
from ridgeward import vocab_events as vocab

_SUMMARY_SQL = (
    "WITH d AS (SELECT ? AS day) SELECT "
    "(SELECT COUNT(*) FROM events) AS events_total, "
    "(SELECT COUNT(*) FROM events, d WHERE date(starts_at) = d.day) "
    "AS events_starting, "
    "(SELECT COUNT(*) FROM events WHERE status = 'running') AS events_running, "
    "(SELECT COUNT(*) FROM events WHERE status = 'full') AS events_full, "
    "(SELECT COUNT(*) FROM event_entries "
    "WHERE status IN ('entered', 'checked_in')) AS confirmed_entries, "
    "(SELECT COUNT(*) FROM event_entries WHERE status = 'waitlisted') "
    "AS waitlisted_entries, "
    "(SELECT COUNT(*) FROM event_entries WHERE status = 'checked_in') "
    "AS checked_in_entries, "
    "(SELECT COUNT(*) FROM event_results) AS results_recorded, "
    "(SELECT COUNT(*) FROM event_results WHERE outcome = 'finished') "
    "AS finishers, "
    "(SELECT COUNT(*) FROM event_protests WHERE status = 'filed') "
    "AS open_protests, "
    "(SELECT COUNT(*) FROM event_entries en JOIN events e ON e.id = en.event_id "
    "WHERE e.status = 'running' AND en.status IN ('entered', 'checked_in') "
    "AND NOT EXISTS (SELECT 1 FROM event_results r WHERE r.entry_id = en.id)) "
    "AS unresulted_running, "
    "(SELECT COALESCE(SUM(fee_paid_cents), 0) FROM event_entries) AS gross_cents, "
    "(SELECT COALESCE(SUM(fee_refunded_cents), 0) FROM event_entries) "
    "AS refunded_cents"
)
_SUMMARY_FIELDS_TEXT = (
    "events_total events_starting events_running events_full confirmed_entries "
    "waitlisted_entries checked_in_entries results_recorded finishers "
    "open_protests unresulted_running gross_cents refunded_cents"
)


def summary(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    day = terrain_common.as_of_date(as_of)
    row = conn.execute(_SUMMARY_SQL, (timeutil.format_date(day),)).fetchone()
    report: dict[str, object] = {"as_of": timeutil.format_date(day)}
    for field in _SUMMARY_FIELDS_TEXT.split():
        report[field] = int(row[field])
    by_status = dict.fromkeys(vocab.EVENT_STATUSES, 0)
    for status_row in conn.execute(
        "SELECT status, COUNT(*) AS n FROM events GROUP BY status"
    ).fetchall():
        by_status[str(status_row["status"])] = int(status_row["n"])
    report["events_by_status"] = by_status
    report["net_cents"] = int(row["gross_cents"]) - int(row["refunded_cents"])
    report["attention"] = int(row["open_protests"]) + int(row["unresulted_running"])
    return report


def entries_report(conn: sqlite3.Connection, *, event_code: str | None = None) -> dict[str, object]:
    """Entries by event and category, with the waitlist surfaced."""
    event_pk = int(str(event_register.get_event(conn, event_code)["id"])) if event_code else None
    rows = conn.execute(
        "SELECT e.code AS event_code, e.status AS event_status, "
        "en.category AS category, COUNT(*) AS entries, "
        "COALESCE(SUM(en.status = 'entered'), 0) AS entered, "
        "COALESCE(SUM(en.status = 'checked_in'), 0) AS checked_in, "
        "COALESCE(SUM(en.status = 'waitlisted'), 0) AS waitlisted, "
        "COALESCE(SUM(en.status = 'withdrawn'), 0) AS withdrawn, "
        "COALESCE(SUM(en.status = 'refunded'), 0) AS refunded, "
        "COALESCE(SUM(en.fee_paid_cents - en.fee_refunded_cents), 0) AS net_cents "
        "FROM event_entries en JOIN events e ON e.id = en.event_id "
        "WHERE (? IS NULL OR en.event_id = ?) "
        "GROUP BY e.id, en.category ORDER BY e.starts_at, en.category",
        (event_pk, event_pk),
    ).fetchall()
    buckets = [
        {
            "event_code": str(row["event_code"]),
            "event_status": str(row["event_status"]),
            "category": str(row["category"]),
            "entries": int(row["entries"]),
            "entered": int(row["entered"]),
            "checked_in": int(row["checked_in"]),
            "waitlisted": int(row["waitlisted"]),
            "withdrawn": int(row["withdrawn"]),
            "refunded": int(row["refunded"]),
            "net_cents": int(row["net_cents"]),
        }
        for row in rows
    ]
    unchecked_running = conn.execute(
        "SELECT COUNT(*) AS n FROM event_entries en "
        "JOIN events e ON e.id = en.event_id "
        "WHERE e.status = 'running' AND en.status = 'entered' "
        "AND (? IS NULL OR en.event_id = ?)",
        (event_pk, event_pk),
    ).fetchone()
    return {
        "event_code": event_code,
        "rows": buckets,
        "entries_total": sum(tc.num(bucket, "entries") for bucket in buckets),
        "waitlisted_total": sum(tc.num(bucket, "waitlisted") for bucket in buckets),
        "net_cents": sum(tc.num(bucket, "net_cents") for bucket in buckets),
        "attention": sum(tc.num(bucket, "waitlisted") for bucket in buckets)
        + int(unchecked_running["n"]),
    }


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


_REVENUE_KEYS = {"event": "e.code", "kind": "e.kind", "day": "en.entered_on"}


def revenue(
    conn: sqlite3.Connection,
    *,
    by: str = "event",
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Exact-cent entry revenue; refunds stay with their entry."""
    grouping = validation.require_choice(by, "by", vocab.REVENUE_GROUPINGS)
    start_day, end_day = snowmaking_common.date_range(from_on, to_on)
    start = timeutil.format_date(start_day) if start_day else None
    end = timeutil.format_date(end_day) if end_day else None
    key_sql = _REVENUE_KEYS[grouping]
    rows = conn.execute(
        f"SELECT {key_sql} AS grp, COUNT(*) AS entries, "
        "SUM(en.fee_paid_cents) AS gross_cents, "
        "SUM(en.fee_refunded_cents) AS refunded_cents "
        "FROM event_entries en JOIN events e ON e.id = en.event_id "
        "WHERE (? IS NULL OR en.entered_on >= ?) "
        "AND (? IS NULL OR en.entered_on <= ?) "
        f"GROUP BY {key_sql} ORDER BY grp",
        (start, start, end, end),
    ).fetchall()
    buckets = [
        {
            "group": str(row["grp"]),
            "entries": int(row["entries"]),
            "gross_cents": int(row["gross_cents"]),
            "refunded_cents": int(row["refunded_cents"]),
            "net_cents": int(row["gross_cents"]) - int(row["refunded_cents"]),
        }
        for row in rows
    ]
    return {
        "by": grouping,
        "from_on": start,
        "to_on": end,
        "rows": buckets,
        "totals": {
            "entries": sum(tc.num(bucket, "entries") for bucket in buckets),
            "gross_cents": sum(tc.num(bucket, "gross_cents") for bucket in buckets),
            "refunded_cents": sum(tc.num(bucket, "refunded_cents") for bucket in buckets),
            "net_cents": sum(tc.num(bucket, "net_cents") for bucket in buckets),
        },
    }
