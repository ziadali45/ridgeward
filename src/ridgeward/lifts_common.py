"""Shared mechanics for the lift-operations modules.

One select builds the register row with its derived safety state --
latest check, latest inspection, open defect counts, and the open
operating day -- as correlated subqueries, so list and show never
degrade into a query per lift. The open blockers are derived in
Python from those exact fields against an as-of date, and the same
derivation gates the daily open command, so what the register shows
is what opening enforces.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from ridgeward import records, snowmaking_common, terrain_common, timeutil, validation
from ridgeward import vocab_lifts as vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

past_date = terrain_common.past_date
as_of_date = terrain_common.as_of_date
event_datetime = terrain_common.event_datetime
apply_updates = terrain_common.apply_updates
date_range = snowmaking_common.date_range
ratio_round = snowmaking_common.ratio_round

_LATEST_CHECK = (
    "(SELECT c.{col} FROM lift_checks c WHERE c.lift_id = l.id "
    "ORDER BY c.checked_at DESC, c.id DESC LIMIT 1)"
)
_LATEST_INSPECTION = (
    "(SELECT i.{col} FROM lift_inspections i WHERE i.lift_id = l.id "
    "ORDER BY i.inspected_on DESC, i.id DESC LIMIT 1)"
)
LIFT_SELECT = (
    "SELECT l.*, z.code AS zone_code, "
    "(SELECT COUNT(*) FROM lift_defects d WHERE d.lift_id = l.id "
    "AND d.status IN ('open', 'in_progress')) AS open_defects, "
    "(SELECT COUNT(*) FROM lift_defects d WHERE d.lift_id = l.id "
    "AND d.status IN ('open', 'in_progress') AND d.severity = 'critical') "
    "AS open_critical_defects, "
    "(SELECT COUNT(*) FROM lift_checks c WHERE c.lift_id = l.id) AS checks_total, "
    "(SELECT COUNT(*) FROM lift_operations o WHERE o.lift_id = l.id) "
    "AS operations_total, "
    "(SELECT o.id FROM lift_operations o WHERE o.lift_id = l.id "
    "AND o.status = 'open') AS open_operation_id, "
    "(SELECT o.opened_at FROM lift_operations o WHERE o.lift_id = l.id "
    "AND o.status = 'open') AS open_operation_opened_at, "
    + _LATEST_CHECK.format(col="checked_at")
    + " AS last_check_at, "
    + _LATEST_CHECK.format(col="result")
    + " AS last_check_result, "
    + _LATEST_INSPECTION.format(col="kind")
    + " AS last_inspection_kind, "
    + _LATEST_INSPECTION.format(col="inspected_on")
    + " AS last_inspection_on, "
    + _LATEST_INSPECTION.format(col="result")
    + " AS last_inspection_result, "
    + _LATEST_INSPECTION.format(col="next_due_on")
    + " AS inspection_next_due_on "
    "FROM lifts l JOIN zones z ON z.id = l.zone_id "
)
_LIFT_FIELDS_TEXT = (
    "id code zone_code name kind status capacity_per_hour length_m vertical_m "
    "carriers wind_limit_kmh installed_on open_defects open_critical_defects "
    "checks_total operations_total open_operation_id open_operation_opened_at "
    "last_check_at last_check_result last_inspection_kind last_inspection_on "
    "last_inspection_result inspection_next_due_on notes"
)
LIFT_FIELDS: tuple[str, ...] = tuple(_LIFT_FIELDS_TEXT.split())


def inspection_state(lift: dict[str, object], as_of: date) -> tuple[str, int]:
    """Latest-inspection state and whole overdue days at ``as_of``."""
    if lift["last_inspection_on"] is None:
        return "never", 0
    if lift["last_inspection_result"] == "fail":
        return "failed", 0
    due = timeutil.parse_stored_date(str(lift["inspection_next_due_on"]))
    overdue = (as_of - due).days
    return ("overdue", overdue) if overdue > 0 else ("current", 0)


def open_blockers(lift: dict[str, object], on_day: date) -> list[str]:
    """Why this lift may not open on ``on_day``; empty means it may."""
    blockers: list[str] = []
    if lift["status"] != "standby":
        blockers.append(f"status_{lift['status']}")
    checked_at = lift["last_check_at"]
    checked_day = str(checked_at)[:10] if checked_at else None
    if checked_day != on_day.isoformat():
        blockers.append("no_check_today")
    elif lift["last_check_result"] != "pass":
        blockers.append("check_failed_today")
    state, _days = inspection_state(lift, on_day)
    if state != "current":
        blockers.append(f"inspection_{state}")
    if int(str(lift["open_critical_defects"])) > 0:
        blockers.append("open_critical_defect")
    return blockers


def lift_dict(row: sqlite3.Row, as_of: date) -> dict[str, object]:
    lift = records.row_dict(row, LIFT_FIELDS)
    state, overdue = inspection_state(lift, as_of)
    checked_at = lift["last_check_at"]
    lift["checked_today"] = bool(checked_at) and str(checked_at)[:10] == as_of.isoformat()
    lift["inspection_state"] = state
    lift["inspection_overdue_days"] = overdue
    lift["open_blockers"] = open_blockers(lift, as_of)
    return lift


def get_lift(
    conn: sqlite3.Connection, code: str, *, as_of: date | None = None
) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, LIFT_SELECT + "WHERE l.code = ?", code, "lift", "lift_not_found"
    )
    return lift_dict(row, as_of or timeutil.today_utc())


def require_not_retired(lift: dict[str, object], action: str) -> None:
    if lift["status"] == "retired":
        raise ConflictError(
            f"lift {lift['code']} is retired and cannot {action}", code="lift_retired"
        )


def parse_check_results(text: str | None) -> list[tuple[str, bool, str]]:
    """``cable:pass,brakes:fail,...`` covering every item exactly once."""
    raw = validation.require_text(text, "results", max_length=500)
    answers: dict[str, str] = {}
    for part in raw.split(","):
        item, sep, result = part.strip().partition(":")
        item = item.strip().lower()
        result = result.strip().lower()
        if not sep or item not in vocab.CHECK_ITEM_NAMES or result not in vocab.CHECK_RESULTS:
            raise ValidationError(
                f"results entry {part.strip()!r} must be item:pass or item:fail "
                f"for one of {', '.join(vocab.CHECK_ITEM_NAMES)}",
                code="invalid_check_results",
            )
        if item in answers:
            raise ValidationError(
                f"results answer {item} twice", code="invalid_check_results"
            )
        answers[item] = result
    missing = [name for name in vocab.CHECK_ITEM_NAMES if name not in answers]
    if missing:
        raise ValidationError(
            f"results must answer every checklist item; missing {', '.join(missing)}",
            code="invalid_check_results",
        )
    return [(name, critical, answers[name]) for name, critical in vocab.CHECK_ITEMS]


def minutes_between(start: datetime, end: datetime) -> int:
    """Exact whole minutes of an interval already known ordered."""
    return int((end - start).total_seconds()) // 60


def close_open_operation(
    store: Store, actor: str, lift: dict[str, object], *, at: datetime, reason: str
) -> bool:
    """Close a running lift's day at ``at``; False when none is open.

    An active wind hold ends at the same instant. The stop time must
    fall after opening and on the opening day, so a backdated safety
    stop can never rewrite a day that already ran.
    """
    row = store.conn.execute(
        "SELECT id, opened_at FROM lift_operations WHERE lift_id = ? AND status = 'open'",
        (lift["id"],),
    ).fetchone()
    if row is None:
        return False
    opened = timeutil.parse_stored_datetime(str(row["opened_at"]))
    if at <= opened or at.date() != opened.date():
        raise ValidationError(
            f"stop time must be after the {row['opened_at']} opening, on the same day",
            code="invalid_interval",
        )
    stamp = timeutil.format_datetime(at)
    hold = store.conn.execute(
        "SELECT id, started_at FROM lift_holds WHERE operation_id = ? AND ended_at IS NULL",
        (row["id"],),
    ).fetchone()
    if hold is not None:
        if at <= timeutil.parse_stored_datetime(str(hold["started_at"])):
            raise ValidationError(
                "stop time must be after the active wind hold started",
                code="invalid_interval",
            )
        store.conn.execute(
            "UPDATE lift_holds SET ended_at = ?, updated_at = ? WHERE id = ?",
            (stamp, timeutil.now_stamp(), hold["id"]),
        )
    store.conn.execute(
        "UPDATE lift_operations SET status = 'closed', closed_at = ?, "
        "close_reason = ?, updated_at = ? WHERE id = ?",
        (stamp, reason, timeutil.now_stamp(), row["id"]),
    )
    store.audit(
        actor,
        "close",
        "lift_operation",
        int(row["id"]),
        {"lift": lift["code"], "reason": reason, "minutes": minutes_between(opened, at)},
    )
    return True


def set_status(
    store: Store, actor: str, lift: dict[str, object], status: str, *, reason: str
) -> None:
    """Move a lift's stored status with audit; no-op when already there."""
    if lift["status"] == status:
        return
    store.conn.execute(
        "UPDATE lifts SET status = ?, updated_at = ? WHERE id = ?",
        (status, timeutil.now_stamp(), lift["id"]),
    )
    store.audit(
        actor,
        "status",
        "lift",
        records.record_id(lift),
        {"code": lift["code"], "from": lift["status"], "to": status, "reason": reason},
    )
    lift["status"] = status


def safety_stop(
    store: Store,
    actor: str,
    lift: dict[str, object],
    *,
    to_status: str,
    at: datetime,
    reason: str,
) -> None:
    """Stop a lift for safety: close its day if running, then set status."""
    if lift["status"] == "operating":
        close_open_operation(store, actor, lift, at=at, reason=reason)
    set_status(store, actor, lift, to_status, reason=reason)


def lift_pk(conn: sqlite3.Connection, lift_code: str | None) -> int | None:
    """A lift filter code as its id, or None for no filter."""
    if not lift_code:
        return None
    return records.record_id(get_lift(conn, lift_code))


def period_params(
    from_on: str | None, to_on: str | None
) -> tuple[str | None, str | None]:
    """An optional report period as ISO day strings for SQL bounds."""
    from_day, to_day = date_range(from_on, to_on)
    return (
        from_day.isoformat() if from_day else None,
        to_day.isoformat() if to_day else None,
    )


def insert_event(
    store: Store,
    actor: str,
    action: str,
    entity: str,
    sql: str,
    values: tuple[object, ...],
    detail: dict[str, object],
) -> int:
    """Insert one event row with the shared created/updated tail.

    Check, inspection, operation, and hold inserts all end in equal
    created/updated stamps audited with a detail dict; the literal SQL
    (ending ``created_at, updated_at)``) and values stay at the call
    site, only the stamp tail lives here.
    """
    stamp = timeutil.now_stamp()
    return store.insert_audited(actor, action, entity, sql, (*values, stamp, stamp), detail)
