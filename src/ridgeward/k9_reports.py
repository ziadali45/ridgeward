"""K9 team summary and handler workload reports.

Split from k9_readiness: per-dog readiness judgement stays
there; these reports aggregate it for coordinators.
"""

from __future__ import annotations

from datetime import timedelta

from ridgeward import (
    k9_certifications,
    k9_health,
    k9_readiness,
    records,
    timeutil,
    validation,
    vocab_k9,
)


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
    judged = k9_readiness.readiness(conn, at=f"{stamp}T23:59:59")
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
