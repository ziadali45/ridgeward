"""K9 readiness, team summary, and handler workload.

Readiness is one judgement composed from the same gates deployment
enforces, plus the softer weekly ones: operational status, a valid
avalanche-search certification, no uncleared injury, vet care in
date, the weekly training target met, and enough rest since the last
deployment returned. Every blocker is named, so the report is a work
list, not just a colour. One query gathers every dog's facts; the
blockers are judged in Python from that single result.
"""

from __future__ import annotations

from datetime import timedelta

from ridgeward import (
    k9_certifications,
    k9_common,
    k9_health,
    records,
    timeutil,
    validation,
    vocab_k9,
)

_READINESS_SQL = (
    "SELECT d.code AS dog_code, d.status AS dog_status, "
    "h.code AS handler_code, "
    "EXISTS (SELECT 1 FROM k9_certifications c WHERE c.dog_id = d.id "
    "AND c.kind = ? AND c.issued_on <= ? AND c.expires_on >= ?) "
    "AS cert_valid, "
    "(SELECT MAX(v.on_date) FROM k9_vet_visits v WHERE v.dog_id = d.id "
    "AND v.kind = 'injury' AND v.on_date <= ?) AS last_injury_on, "
    "(SELECT MAX(v.on_date) FROM k9_vet_visits v WHERE v.dog_id = d.id "
    "AND v.cleared = 1 AND v.on_date <= ?) AS last_cleared_on, "
    "(SELECT v.on_date FROM k9_vet_visits v WHERE v.dog_id = d.id "
    "AND v.on_date <= ? ORDER BY v.on_date DESC, v.id DESC LIMIT 1) "
    "AS last_vet_on, "
    "(SELECT v.next_due_on FROM k9_vet_visits v WHERE v.dog_id = d.id "
    "AND v.on_date <= ? ORDER BY v.on_date DESC, v.id DESC LIMIT 1) "
    "AS vet_next_due_on, "
    "COALESCE((SELECT SUM(t.duration_minutes) FROM k9_training_sessions t "
    "WHERE t.dog_id = d.id AND t.on_date >= ? AND t.on_date <= ?), 0) "
    "AS training_minutes, "
    "EXISTS (SELECT 1 FROM k9_deployments p WHERE p.dog_id = d.id "
    "AND p.returned_at IS NULL AND p.deployed_at <= ?) AS deployed_now, "
    "(SELECT MAX(p.returned_at) FROM k9_deployments p WHERE p.dog_id = d.id "
    "AND p.returned_at IS NOT NULL AND p.returned_at <= ?) "
    "AS last_returned_at "
    "FROM k9_dogs d JOIN members h ON h.id = d.handler_id "
    "WHERE d.status != 'retired' AND (? IS NULL OR d.id = ?) ORDER BY d.code"
)


def readiness(
    conn: records.Connection,
    *,
    at: str | None = None,
    rest_hours: int = vocab_k9.DEFAULT_REST_HOURS,
    target_minutes: int = vocab_k9.WEEKLY_TRAINING_TARGET_MINUTES,
    dog_code: str | None = None,
) -> list[dict[str, object]]:
    """Per-dog readiness with named blockers, judged at one moment."""
    rest = validation.require_int(rest_hours, "rest_hours", minimum=0, maximum=168)
    target = validation.require_int(target_minutes, "target_minutes", minimum=1, maximum=10080)
    moment = timeutil.parse_datetime(at, "at") if at else timeutil.now_utc()
    day = moment.date()
    monday = day - timedelta(days=day.weekday())
    sunday = monday + timedelta(days=6)
    dog_pk = records.record_id(k9_common.get_dog(conn, dog_code)) if dog_code else None
    day_stamp = timeutil.format_date(day)
    moment_stamp = timeutil.format_datetime(moment)
    rows = conn.execute(
        _READINESS_SQL,
        (
            vocab_k9.OPERATIONAL_CERT_KIND,
            day_stamp,
            day_stamp,
            day_stamp,
            day_stamp,
            day_stamp,
            day_stamp,
            timeutil.format_date(monday),
            timeutil.format_date(sunday),
            moment_stamp,
            moment_stamp,
            dog_pk,
            dog_pk,
        ),
    ).fetchall()
    report = []
    for row in rows:
        blockers: list[str] = []
        if row["dog_status"] != "operational":
            blockers.append("not_operational")
        if not row["cert_valid"]:
            blockers.append("certification_invalid")
        injury = row["last_injury_on"]
        cleared = row["last_cleared_on"]
        if injury is not None and (cleared is None or str(cleared) < str(injury)):
            blockers.append("injury_blocked")
        if row["last_vet_on"] is None:
            blockers.append("vet_never_seen")
            vet_due = None
        else:
            if row["vet_next_due_on"] is not None:
                due_day = timeutil.parse_stored_date(str(row["vet_next_due_on"]))
            else:
                seen = timeutil.parse_stored_date(str(row["last_vet_on"]))
                due_day = seen + timedelta(days=vocab_k9.VET_DEFAULT_INTERVAL_DAYS)
            vet_due = timeutil.format_date(due_day)
            if due_day < day:
                blockers.append("vet_overdue")
        minutes = int(row["training_minutes"])
        if minutes < target:
            blockers.append("training_below_target")
        rest_until = None
        if row["deployed_now"]:
            blockers.append("currently_deployed")
        elif row["last_returned_at"] is not None:
            returned = timeutil.parse_stored_datetime(str(row["last_returned_at"]))
            ready_at = returned + timedelta(hours=rest)
            rest_until = timeutil.format_datetime(ready_at)
            if moment < ready_at:
                blockers.append("rest_insufficient")
        report.append(
            {
                "dog_code": row["dog_code"],
                "dog_status": row["dog_status"],
                "handler_code": row["handler_code"],
                "ready": not blockers,
                "blockers": blockers,
                "cert_valid": bool(row["cert_valid"]),
                "vet_due_on": vet_due,
                "training_minutes": minutes,
                "target_minutes": target,
                "last_returned_at": row["last_returned_at"],
                "rest_until": rest_until,
            }
        )
    return report


def summary(conn: records.Connection, *, as_of: str | None = None) -> dict[str, object]:
    """Team counts and the problems a coordinator must clear."""
    day = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    stamp = timeutil.format_date(day)
    status_rows = conn.execute(
        "SELECT status, COUNT(*) AS n FROM k9_dogs GROUP BY status"
    ).fetchall()
    by_status = dict.fromkeys(vocab_k9.DOG_STATUSES, 0)
    for row in status_rows:
        by_status[str(row["status"])] = int(row["n"])
    deploy_row = conn.execute(
        "SELECT COUNT(*) AS total, "
        "SUM(CASE WHEN returned_at IS NULL THEN 1 ELSE 0 END) AS open_count, "
        "SUM(CASE WHEN outcome = 'find' THEN 1 ELSE 0 END) AS finds "
        "FROM k9_deployments"
    ).fetchone()
    monday = day - timedelta(days=day.weekday())
    training_row = conn.execute(
        "SELECT COALESCE(SUM(duration_minutes), 0) AS minutes, COUNT(*) AS sessions "
        "FROM k9_training_sessions WHERE on_date >= ? AND on_date <= ?",
        (timeutil.format_date(monday), stamp),
    ).fetchone()
    judged = readiness(conn, at=f"{stamp}T23:59:59")
    ready_dogs = [row["dog_code"] for row in judged if row["ready"]]
    unready_operational = [
        row["dog_code"] for row in judged if row["dog_status"] == "operational" and not row["ready"]
    ]
    expiring = k9_certifications.expiring_certifications(conn, as_of=stamp)
    vet_overdue = k9_health.overdue_vet(conn, as_of=stamp)
    return {
        "as_of": stamp,
        "dogs": sum(by_status.values()),
        "by_status": by_status,
        "ready": len(ready_dogs),
        "ready_dogs": ready_dogs,
        "unready_operational": unready_operational,
        "certifications_expiring": len(expiring),
        "vet_overdue": len(vet_overdue),
        "deployments": int(deploy_row["total"] or 0),
        "deployments_open": int(deploy_row["open_count"] or 0),
        "finds": int(deploy_row["finds"] or 0),
        "training_minutes_week": int(training_row["minutes"]),
        "training_sessions_week": int(training_row["sessions"]),
        "problems": len(unready_operational) + len(expiring) + len(vet_overdue),
    }


def handler_workload(
    conn: records.Connection,
    *,
    as_of: str | None = None,
    days: int = 90,
) -> list[dict[str, object]]:
    """Dogs carried and work done per handler over a trailing window."""
    window = validation.require_int(days, "days", minimum=1, maximum=3650)
    day = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    start = day - timedelta(days=window - 1)
    start_stamp = timeutil.format_date(start)
    end_stamp = timeutil.format_date(day)
    rows = conn.execute(
        "SELECT m.code AS handler_code, m.name AS handler_name, "
        "(SELECT COUNT(*) FROM k9_dogs d WHERE d.handler_id = m.id "
        "AND d.status != 'retired') AS dogs, "
        "(SELECT COUNT(*) FROM k9_dogs d WHERE d.handler_id = m.id "
        "AND d.status = 'operational') AS operational_dogs, "
        "(SELECT COUNT(*) FROM k9_deployments p WHERE p.handler_id = m.id "
        "AND date(p.deployed_at) >= ? AND date(p.deployed_at) <= ?) "
        "AS deployments, "
        "COALESCE((SELECT SUM(CAST((julianday(p.returned_at) "
        "- julianday(p.deployed_at)) * 1440 AS INTEGER)) "
        "FROM k9_deployments p WHERE p.handler_id = m.id "
        "AND p.returned_at IS NOT NULL "
        "AND date(p.deployed_at) >= ? AND date(p.deployed_at) <= ?), 0) "
        "AS deployment_minutes, "
        "(SELECT COUNT(*) FROM k9_training_sessions t "
        "WHERE t.handler_id = m.id AND t.on_date >= ? AND t.on_date <= ?) "
        "AS training_sessions, "
        "COALESCE((SELECT SUM(t.duration_minutes) "
        "FROM k9_training_sessions t WHERE t.handler_id = m.id "
        "AND t.on_date >= ? AND t.on_date <= ?), 0) AS training_minutes "
        "FROM members m WHERE EXISTS (SELECT 1 FROM k9_dogs d "
        "WHERE d.handler_id = m.id) "
        "OR EXISTS (SELECT 1 FROM k9_deployments p WHERE p.handler_id = m.id) "
        "OR EXISTS (SELECT 1 FROM k9_training_sessions t "
        "WHERE t.handler_id = m.id) "
        "ORDER BY deployment_minutes DESC, training_minutes DESC, m.code",
        (start_stamp, end_stamp) * 4,
    ).fetchall()
    return [
        {
            "handler_code": row["handler_code"],
            "handler_name": row["handler_name"],
            "dogs": int(row["dogs"]),
            "operational_dogs": int(row["operational_dogs"]),
            "deployments": int(row["deployments"]),
            "deployment_minutes": int(row["deployment_minutes"]),
            "training_sessions": int(row["training_sessions"]),
            "training_minutes": int(row["training_minutes"]),
            "window_days": window,
            "from_on": start_stamp,
            "to_on": end_stamp,
        }
        for row in rows
    ]
