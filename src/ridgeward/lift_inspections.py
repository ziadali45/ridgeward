"""Periodic lift inspections: monthly and annual, exact due dates.

The next due date is a fixed day count after the inspection (monthly
30, annual 365). A failed inspection closes the lift at once --
stopping and closing its day if running -- and only a later passing
inspection returns it, to standby or to maintenance when a critical
defect is still open. An overdue latest inspection blocks operating
through the register's blockers; the due report lists every lift
whose inspection state is not current.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import lifts_common, members, records, timeutil, validation
from ridgeward import vocab_lifts as vocab
from ridgeward.errors import ValidationError
from ridgeward.store import Store

_INSPECTION_SELECT = (
    "SELECT i.*, l.code AS lift_code, m.code AS inspector_code "
    "FROM lift_inspections i JOIN lifts l ON l.id = i.lift_id "
    "JOIN members m ON m.id = i.inspector_id "
)
_INSPECTION_FIELDS_TEXT = (
    "id lift_code inspector_code kind inspected_on result next_due_on notes"
)
_INSPECTION_FIELDS: tuple[str, ...] = tuple(_INSPECTION_FIELDS_TEXT.split())


def record_inspection(
    store: Store,
    actor: str,
    *,
    lift_code: str,
    inspector_code: str,
    kind: str,
    result: str,
    inspected_on: str | None = None,
    at: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_kind = validation.require_choice(kind, "kind", vocab.INSPECTION_KINDS)
    clean_result = validation.require_choice(result, "result", vocab.INSPECTION_RESULTS)
    stop_at = lifts_common.event_datetime(at, "at") if at else None
    on_day = lifts_common.past_date(inspected_on, "inspected_on")
    if stop_at is not None and inspected_on and stop_at.date() != on_day:
        raise ValidationError(
            "at and inspected_on must fall on the same day", code="invalid_interval"
        )
    if stop_at is not None and not inspected_on:
        on_day = stop_at.date()
    next_due = on_day + timedelta(days=vocab.INSPECTION_INTERVAL_DAYS[clean_kind])
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        lift = lifts_common.get_lift(store.conn, lift_code, as_of=on_day)
        lifts_common.require_not_retired(lift, "be inspected")
        inspector_pk = members.active_member_id(store.conn, inspector_code, "inspector")
        inspection_id = store.insert_audited(
            actor,
            "record",
            "lift_inspection",
            "INSERT INTO lift_inspections(lift_id, inspector_id, kind, inspected_on, "
            "result, next_due_on, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                lift["id"],
                inspector_pk,
                clean_kind,
                on_day.isoformat(),
                clean_result,
                next_due.isoformat(),
                validation.optional_text(notes, "notes"),
                stamp,
                stamp,
            ),
            {"lift": lift["code"], "kind": clean_kind, "result": clean_result},
        )
        if clean_result == "fail":
            if lift["status"] == "operating" and stop_at is None:
                raise ValidationError(
                    "a failed inspection stopping a running lift requires --at "
                    "so the operating day closes at an exact time",
                    code="missing_field",
                )
            lifts_common.safety_stop(
                store, actor, lift, to_status="closed",
                at=stop_at or timeutil.now_utc(), reason="inspection_failed"
            )
        elif lift["status"] == "closed":
            target = "maintenance" if int(str(lift["open_critical_defects"])) else "standby"
            lifts_common.set_status(store, actor, lift, target, reason="inspection_passed")
    row = store.conn.execute(
        _INSPECTION_SELECT + "WHERE i.id = ?", (inspection_id,)
    ).fetchone()
    return records.row_dict(row, _INSPECTION_FIELDS)


def list_inspections(
    conn: sqlite3.Connection,
    *,
    lift_code: str | None = None,
    kind: str | None = None,
    result: str | None = None,
) -> list[dict[str, object]]:
    lift_pk = records.record_id(lifts_common.get_lift(conn, lift_code)) if lift_code else None
    clean_kind = validation.optional_choice(kind, "kind", vocab.INSPECTION_KINDS)
    clean_result = validation.optional_choice(result, "result", vocab.INSPECTION_RESULTS)
    rows = conn.execute(
        _INSPECTION_SELECT
        + "WHERE (? IS NULL OR i.lift_id = ?) AND (? IS NULL OR i.kind = ?) "
        "AND (? IS NULL OR i.result = ?) "
        "ORDER BY i.inspected_on DESC, i.id DESC",
        (lift_pk,) * 2 + (clean_kind,) * 2 + (clean_result,) * 2,
    ).fetchall()
    return [records.row_dict(row, _INSPECTION_FIELDS) for row in rows]


def inspections_due(
    conn: sqlite3.Connection, *, as_of: str | None = None
) -> list[dict[str, object]]:
    """Non-retired lifts whose latest inspection is not current."""
    on_day = lifts_common.as_of_date(as_of)
    rows = conn.execute(
        lifts_common.LIFT_SELECT + "WHERE l.status != 'retired' ORDER BY l.code"
    ).fetchall()
    due = []
    for row in rows:
        lift = lifts_common.lift_dict(row, on_day)
        if lift["inspection_state"] == "current":
            continue
        due.append(
            {
                "lift_code": lift["code"],
                "name": lift["name"],
                "status": lift["status"],
                "inspection_state": lift["inspection_state"],
                "last_inspection_kind": lift["last_inspection_kind"],
                "last_inspection_on": lift["last_inspection_on"],
                "last_inspection_result": lift["last_inspection_result"],
                "inspection_next_due_on": lift["inspection_next_due_on"],
                "inspection_overdue_days": lift["inspection_overdue_days"],
                "as_of": on_day.isoformat(),
            }
        )
    return due
