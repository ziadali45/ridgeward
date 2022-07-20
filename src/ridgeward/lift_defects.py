"""Lift defects: severity decides whether the lift stops.

A critical defect forces the lift into maintenance at report time,
stopping and closing its operating day if it was running. Resolving
the last open critical defect returns a maintenance lift to standby;
the daily check and inspection gates still decide about operating.
Resolution needs a written resolution and a time at or after the
report, so the record shows what was actually done.
"""

from __future__ import annotations

import sqlite3

from ridgeward import lifts_common, members, records, timeutil, validation
from ridgeward import vocab_lifts as vocab
from ridgeward.errors import ValidationError
from ridgeward.store import Store

_DEFECT_SELECT = (
    "SELECT d.*, l.code AS lift_code, m.code AS reported_by_code "
    "FROM lift_defects d JOIN lifts l ON l.id = d.lift_id "
    "JOIN members m ON m.id = d.reported_by_id "
)
_DEFECT_FIELDS_TEXT = (
    "id code lift_code title severity status reported_by_code reported_at "
    "resolved_at resolution notes"
)
_DEFECT_FIELDS: tuple[str, ...] = tuple(_DEFECT_FIELDS_TEXT.split())
_SEVERITY_ORDER = "CASE d.severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 " \
    "WHEN 'normal' THEN 2 ELSE 3 END"


def get_defect(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _DEFECT_SELECT + "WHERE d.code = ?", code, "lift defect", "defect_not_found"
    )
    return records.row_dict(row, _DEFECT_FIELDS)


def create_defect(
    store: Store,
    actor: str,
    *,
    code: str,
    lift_code: str,
    title: str,
    reported_by_code: str,
    severity: str = "normal",
    reported_at: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "defect code")
    clean_title = validation.require_text(title, "title", max_length=200)
    clean_severity = validation.require_choice(severity, "severity", vocab.DEFECT_SEVERITIES)
    when = lifts_common.event_datetime(reported_at, "reported_at")
    with store.write_transaction():
        lift = lifts_common.get_lift(store.conn, lift_code, as_of=when.date())
        lifts_common.require_not_retired(lift, "take new defects")
        reporter_pk = members.active_member_id(store.conn, reported_by_code, "reporter")
        records.ensure_code_available(
            store.conn, "lift_defects", clean_code, "lift defect", "duplicate_defect_code"
        )
        store.insert_register(
            actor,
            "lift_defect",
            "INSERT INTO lift_defects(code, lift_id, title, severity, status, "
            "reported_by_id, reported_at, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'open', ?, ?, ?, ?, ?)",
            (
                clean_code,
                lift["id"],
                clean_title,
                clean_severity,
                reporter_pk,
                timeutil.format_datetime(when),
                validation.optional_text(notes, "notes"),
            ),
            clean_code,
        )
        if clean_severity == "critical":
            lifts_common.safety_stop(
                store, actor, lift, to_status="maintenance", at=when, reason="critical_defect"
            )
    return get_defect(store.conn, clean_code)


def list_defects(
    conn: sqlite3.Connection,
    *,
    lift_code: str | None = None,
    status: str | None = None,
    severity: str | None = None,
    open_only: bool = False,
    search: str | None = None,
) -> list[dict[str, object]]:
    lift_pk = records.record_id(lifts_common.get_lift(conn, lift_code)) if lift_code else None
    clean_status = validation.optional_choice(status, "status", vocab.DEFECT_STATUSES)
    clean_severity = validation.optional_choice(severity, "severity", vocab.DEFECT_SEVERITIES)
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _DEFECT_SELECT
        + "WHERE (? IS NULL OR d.lift_id = ?) AND (? IS NULL OR d.status = ?) "
        "AND (? IS NULL OR d.severity = ?) "
        "AND (? = 0 OR d.status IN ('open', 'in_progress')) "
        "AND (? IS NULL OR d.code LIKE ? ESCAPE '\\' OR d.title LIKE ? ESCAPE '\\') "
        f"ORDER BY {_SEVERITY_ORDER}, d.reported_at, d.code",
        (lift_pk,) * 2
        + (clean_status,) * 2
        + (clean_severity,) * 2
        + (int(open_only),)
        + (pattern,) * 3,
    ).fetchall()
    return [records.row_dict(row, _DEFECT_FIELDS) for row in rows]


def advance_defect(
    store: Store,
    actor: str,
    code: str,
    status: str,
    *,
    at: str | None = None,
    resolution: str | None = None,
) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab.DEFECT_STATUSES)
    when = lifts_common.event_datetime(at, "at")
    clean_resolution = validation.optional_text(resolution, "resolution")
    if clean_status == "resolved" and not clean_resolution:
        raise ValidationError(
            "resolving a defect requires --resolution saying what was done",
            code="resolution_required",
        )
    with store.write_transaction():
        defect = get_defect(store.conn, code)
        records.require_transition(
            vocab.DEFECT_TRANSITIONS,
            str(defect["status"]),
            clean_status,
            "lift defect",
            str(defect["code"]),
        )
        reported = timeutil.parse_stored_datetime(str(defect["reported_at"]))
        if when < reported:
            raise ValidationError(
                f"at must not be before the {defect['reported_at']} report",
                code="invalid_interval",
            )
        resolved_at = timeutil.format_datetime(when) if clean_status == "resolved" else None
        store.conn.execute(
            "UPDATE lift_defects SET status = ?, resolved_at = ?, resolution = ?, "
            "updated_at = ? WHERE id = ?",
            (clean_status, resolved_at, clean_resolution, timeutil.now_stamp(), defect["id"]),
        )
        store.audit(
            actor,
            "advance",
            "lift_defect",
            records.record_id(defect),
            {"code": defect["code"], "from": defect["status"], "to": clean_status},
        )
        if clean_status == "resolved" and defect["severity"] == "critical":
            lift = lifts_common.get_lift(store.conn, str(defect["lift_code"]), as_of=when.date())
            if lift["status"] == "maintenance" and int(str(lift["open_critical_defects"])) == 0:
                lifts_common.set_status(
                    store, actor, lift, "standby", reason="critical_defect_resolved"
                )
    return get_defect(store.conn, code)
