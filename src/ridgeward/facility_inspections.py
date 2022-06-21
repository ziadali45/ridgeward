"""Facility inspections and their safety holds.

A failed fire inspection closes the facility until a later fire
inspection passes; other kinds record findings without closing
anything. The next due date is stated by the inspector, and the
overdue report reads the latest inspection per facility and kind, so
an old failure superseded by a pass never haunts the report.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import facilities, members, records, timeutil, validation
from ridgeward import vocab_facilities as vocab
from ridgeward.errors import ValidationError
from ridgeward.store import Store

_SELECT = (
    "SELECT i.*, f.code AS facility_code, m.code AS inspector_code "
    "FROM facility_inspections i "
    "JOIN facilities f ON f.id = i.facility_id "
    "JOIN members m ON m.id = i.inspector_id "
)
_FIELDS = (
    "id",
    "code",
    "facility_code",
    "inspector_code",
    "on_date",
    "kind",
    "result",
    "findings_count",
    "next_due_on",
    "notes",
)


def _enrich(inspection: dict[str, object], as_of: date) -> dict[str, object]:
    due = timeutil.parse_stored_date(str(inspection["next_due_on"]))
    inspection["days_until_due"] = (due - as_of).days
    return inspection


def get_inspection(
    conn: sqlite3.Connection, code: str, *, as_of: str | None = None
) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _SELECT + "WHERE i.code = ?", code, "inspection", "inspection_not_found"
    )
    return _enrich(records.row_dict(row, _FIELDS), facilities.parse_day(as_of, "as_of"))


def record_inspection(
    store: Store,
    actor: str,
    code: str,
    *,
    facility_code: str,
    inspector_code: str,
    on_date: str | None = None,
    kind: str,
    result: str,
    findings_count: int = 0,
    next_due_on: str,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "inspection code")
    clean_kind = validation.require_choice(kind, "kind", vocab.INSPECTION_KINDS)
    clean_result = validation.require_choice(result, "result", vocab.INSPECTION_RESULTS)
    findings = validation.require_int(
        findings_count, "findings_count", minimum=0, maximum=vocab.MAX_FINDINGS
    )
    if clean_result == "fail" and findings == 0:
        raise ValidationError(
            "a failed inspection must record at least one finding",
            code="findings_required",
        )
    inspected = facilities.require_not_future(facilities.parse_day(on_date, "on_date"), "on_date")
    next_due = timeutil.parse_date(next_due_on, "next_due_on")
    if next_due <= inspected:
        raise ValidationError("next_due_on must be after on_date", code="invalid_next_due")
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        facility = facilities.get_facility(store.conn, facility_code)
        if inspected < timeutil.parse_stored_date(str(facility["opened_on"])):
            raise ValidationError(
                "on_date must not precede the facility opened_on",
                code="inspection_before_opened",
            )
        inspector_pk = members.member_id(store.conn, inspector_code)
        records.ensure_code_available(
            store.conn,
            "facility_inspections",
            clean_code,
            "inspection",
            "duplicate_inspection_code",
        )
        store.insert_audited(
            actor,
            "create",
            "facility_inspection",
            "INSERT INTO facility_inspections(code, facility_id, inspector_id, on_date, "
            "kind, result, findings_count, next_due_on, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                facility["id"],
                inspector_pk,
                timeutil.format_date(inspected),
                clean_kind,
                clean_result,
                findings,
                timeutil.format_date(next_due),
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "facility": facility["code"], "result": clean_result},
        )
        if clean_kind == "fire" and clean_result == "fail":
            if (
                facility["status"] != "closed"
                or facility["status_reason"] != vocab.RESTRICTION_FIRE_INSPECTION
            ):
                facilities.apply_facility_status(
                    store, actor, facility, "closed", vocab.RESTRICTION_FIRE_INSPECTION
                )
        else:
            facilities.refresh_facility_hold(store, actor, records.record_id(facility))
        facility_after = facilities.get_facility(store.conn, str(facility["code"]))
    inspection = get_inspection(store.conn, clean_code)
    inspection["facility_status"] = facility_after["status"]
    return inspection


def list_inspections(
    conn: sqlite3.Connection,
    *,
    facility_code: str | None = None,
    kind: str | None = None,
    result: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    as_of: str | None = None,
) -> list[dict[str, object]]:
    clean_kind = validation.optional_choice(kind, "kind", vocab.INSPECTION_KINDS)
    clean_result = validation.optional_choice(result, "result", vocab.INSPECTION_RESULTS)
    facility_pk = facilities.facility_id(conn, facility_code) if facility_code else None
    start, end = facilities.window(from_on, to_on)
    when = facilities.parse_day(as_of, "as_of")
    rows = records.list_rows(
        conn,
        _SELECT + "WHERE (? IS NULL OR i.facility_id = ?) AND (? IS NULL OR i.kind = ?) "
        "AND (? IS NULL OR i.result = ?) "
        "AND (? IS NULL OR i.on_date >= ?) AND (? IS NULL OR i.on_date <= ?) "
        "ORDER BY i.on_date DESC, i.code",
        (
            facility_pk,
            facility_pk,
            clean_kind,
            clean_kind,
            clean_result,
            clean_result,
            timeutil.format_date(start) if start else None,
            timeutil.format_date(start) if start else None,
            timeutil.format_date(end) if end else None,
            timeutil.format_date(end) if end else None,
        ),
        _FIELDS,
    )
    return [_enrich(row, when) for row in rows]


def overdue_inspections(
    conn: sqlite3.Connection, *, as_of: str | None = None, facility_code: str | None = None
) -> list[dict[str, object]]:
    """Latest inspection per facility+kind whose next due has passed."""
    when = facilities.parse_day(as_of, "as_of")
    facility_pk = facilities.facility_id(conn, facility_code) if facility_code else None
    rows = records.list_rows(
        conn,
        _SELECT + "WHERE i.id = (SELECT i2.id FROM facility_inspections i2 "
        "  WHERE i2.facility_id = i.facility_id AND i2.kind = i.kind "
        "  ORDER BY i2.on_date DESC, i2.id DESC LIMIT 1) "
        "AND i.next_due_on < ? AND (? IS NULL OR i.facility_id = ?) "
        "ORDER BY i.next_due_on, i.code",
        (timeutil.format_date(when), facility_pk, facility_pk),
        _FIELDS,
    )
    overdue = []
    for row in rows:
        enriched = _enrich(row, when)
        enriched["days_overdue"] = -int(str(enriched["days_until_due"]))
        overdue.append(enriched)
    return overdue
