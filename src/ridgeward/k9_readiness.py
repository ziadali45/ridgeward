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

from datetime import date, datetime, timedelta

from ridgeward import (
    k9_common,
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


def _vet_blocker(row: records.Row, day: date) -> tuple[str | None, str | None]:
    """Vet-care blocker and due date: never seen, or overdue."""
    if row["last_vet_on"] is None:
        return "vet_never_seen", None
    if row["vet_next_due_on"] is not None:
        due_day = timeutil.parse_stored_date(str(row["vet_next_due_on"]))
    else:
        seen = timeutil.parse_stored_date(str(row["last_vet_on"]))
        due_day = seen + timedelta(days=vocab_k9.VET_DEFAULT_INTERVAL_DAYS)
    blocker = "vet_overdue" if due_day < day else None
    return blocker, timeutil.format_date(due_day)


def _dog_blockers(
    row: records.Row, *, day: date, moment: datetime, rest: int, target: int
) -> tuple[list[str], str | None, int, str | None]:
    """Named readiness blockers for one dog, with its vet/rest stamps."""
    blockers: list[str] = []
    if row["dog_status"] != "operational":
        blockers.append("not_operational")
    if not row["cert_valid"]:
        blockers.append("certification_invalid")
    injury = row["last_injury_on"]
    cleared = row["last_cleared_on"]
    if injury is not None and (cleared is None or str(cleared) < str(injury)):
        blockers.append("injury_blocked")
    vet_blocker, vet_due = _vet_blocker(row, day)
    if vet_blocker is not None:
        blockers.append(vet_blocker)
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
    return blockers, vet_due, minutes, rest_until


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
        blockers, vet_due, minutes, rest_until = _dog_blockers(
            row, day=day, moment=moment, rest=rest, target=target
        )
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
