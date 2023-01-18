"""Base facilities and the safety holds that restrict or close them.

A failed service on a critical system (heating, water, electrical,
fire_alarm) restricts its facility until a passing service clears the
last critical failure; generator and septic failures do not restrict
occupancy. A failed fire inspection closes it until a fire pass.
Restrictions record their reason, so recovery only lifts a hold the
rule itself imposed, never a manual one.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date

from ridgeward import records, timeutil, validation, zones
from ridgeward import vocab_facilities as vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_FACILITY_SELECT = (
    "SELECT f.*, z.code AS zone_code FROM facilities f LEFT JOIN zones z ON z.id = f.zone_id "
)
_FACILITY_FIELDS_TEXT = "id code name kind status status_reason capacity zone_code opened_on notes"
_FACILITY_FIELDS: tuple[str, ...] = tuple(_FACILITY_FIELDS_TEXT.split())


def parse_day(value: str | None, field: str) -> date:
    """A required ISO date, or today when the caller omitted it."""
    return timeutil.parse_date(value, field) if value else timeutil.today_utc()


def require_not_future(day: date, field: str) -> date:
    if day > timeutil.today_utc():
        raise ValidationError(f"{field} must not be in the future", code="date_in_future")
    return day


def window(from_on: str | None, to_on: str | None) -> tuple[date | None, date | None]:
    """Validate an optional inclusive date window."""
    start = timeutil.parse_date(from_on, "from_on") if from_on else None
    end = timeutil.parse_date(to_on, "to_on") if to_on else None
    if start is not None and end is not None and end < start:
        raise ValidationError("to_on must not be before from_on", code="invalid_window")
    return start, end


_CONDITION = re.compile(r"^[A-Za-z0-9_ .()'=<>?\\]+$")


def where_clause(filters: tuple[tuple[str, object], ...]) -> tuple[str, tuple[object, ...]]:
    """Build a WHERE clause from optional internal filter conditions.

    Each condition is a literal fragment with ``?`` placeholders (a
    search condition repeats its pattern per placeholder); filters
    whose value is None drop out entirely instead of binding NULLs.
    Conditions are code constants, checked against a strict shape so
    no caller text can reach the SQL.
    """
    clauses: list[str] = []
    values: list[object] = []
    for condition, value in filters:
        if value is None:
            continue
        if not _CONDITION.match(condition) or "?" not in condition:
            raise ValidationError(f"bad filter condition {condition!r}", code="invalid_table")
        clauses.append(condition)
        values.extend([value] * condition.count("?"))
    sql = f"WHERE {' AND '.join(clauses)} " if clauses else ""
    return sql, tuple(values)


def notes_and_stamp(notes: str) -> tuple[str, str]:
    """Cleaned notes plus the creation stamp every insert shares."""
    return validation.optional_text(notes, "notes"), timeutil.now_stamp()


def code_and_name(code: str, label: str, name: str) -> tuple[str, str]:
    """The validated human code and display name a registration needs."""
    return validation.require_code(code, f"{label} code"), validation.require_text(
        name, "name", max_length=160
    )


def get_facility(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _FACILITY_SELECT + "WHERE f.code = ?", code, "facility", "facility_not_found"
    )
    return records.row_dict(row, _FACILITY_FIELDS)


def facility_id(conn: sqlite3.Connection, code: str) -> int:
    return records.record_id(get_facility(conn, code))


def apply_facility_status(
    store: Store, actor: str, facility: dict[str, object], status: str, reason: str
) -> None:
    store.execute_audited(
        actor,
        "status",
        "facility",
        records.record_id(facility),
        "UPDATE facilities SET status = ?, status_reason = ?, updated_at = ? WHERE id = ?",
        (status, reason, timeutil.now_stamp(), facility["id"]),
        {"code": facility["code"], "status": status, "reason": reason},
    )


def critical_failure_open(conn: sqlite3.Connection, facility_pk: int) -> bool:
    kinds = ",".join("?" for _ in vocab.CRITICAL_SYSTEM_KINDS)
    row = conn.execute(
        f"SELECT COUNT(*) AS n FROM building_systems WHERE facility_id = ? "
        f"AND status = 'out_of_service' AND kind IN ({kinds})",
        (facility_pk, *vocab.CRITICAL_SYSTEM_KINDS),
    ).fetchone()
    return int(row["n"]) > 0


def fire_hold_open(conn: sqlite3.Connection, facility_pk: int) -> bool:
    """True when the latest fire inspection failed with no pass since."""
    row = conn.execute(
        "SELECT result FROM facility_inspections WHERE facility_id = ? AND kind = 'fire' "
        "ORDER BY on_date DESC, id DESC LIMIT 1",
        (facility_pk,),
    ).fetchone()
    return row is not None and row["result"] == "fail"


def refresh_facility_hold(store: Store, actor: str, facility_pk: int) -> None:
    """Re-derive a rule-imposed hold after a service or inspection.

    Manual statuses (blank or free-text reason) are left alone; only
    holds this module imposed are lifted or downgraded.
    """
    row = store.conn.execute(
        "SELECT id, code, status, status_reason FROM facilities WHERE id = ?", (facility_pk,)
    ).fetchone()
    facility = records.row_dict(row, ("id", "code", "status", "status_reason"))
    reason = str(facility["status_reason"])
    if reason not in (vocab.RESTRICTION_CRITICAL_SYSTEM, vocab.RESTRICTION_FIRE_INSPECTION):
        return
    if fire_hold_open(store.conn, facility_pk):
        wanted = ("closed", vocab.RESTRICTION_FIRE_INSPECTION)
    elif critical_failure_open(store.conn, facility_pk):
        wanted = ("restricted", vocab.RESTRICTION_CRITICAL_SYSTEM)
    else:
        wanted = ("open", "")
    if (facility["status"], reason) != wanted:
        apply_facility_status(store, actor, facility, wanted[0], wanted[1])


def facility_detail(
    conn: sqlite3.Connection, code: str, *, as_of: str | None = None
) -> dict[str, object]:
    """One facility with its system, work, and inspection counts."""
    facility = get_facility(conn, code)
    when = parse_day(as_of, "as_of")
    row = conn.execute(
        "SELECT "
        "(SELECT COUNT(*) FROM building_systems WHERE facility_id = ?) AS systems, "
        "(SELECT COUNT(*) FROM building_systems WHERE facility_id = ? "
        "  AND status = 'out_of_service') AS systems_out, "
        "(SELECT COUNT(*) FROM work_orders WHERE facility_id = ? "
        "  AND status IN ('open', 'in_progress', 'blocked')) AS open_work, "
        "(SELECT COUNT(*) FROM work_orders WHERE facility_id = ? "
        "  AND status IN ('open', 'in_progress', 'blocked') AND due_on < ?) AS overdue_work, "
        "(SELECT COUNT(*) FROM facility_inspections WHERE facility_id = ?) AS inspections, "
        "(SELECT MAX(on_date) FROM facility_inspections WHERE facility_id = ? "
        "  AND kind = 'fire' AND result = 'pass') AS last_fire_pass_on",
        (facility["id"],) * 4 + (timeutil.format_date(when), facility["id"], facility["id"]),
    ).fetchone()
    facility["as_of"] = timeutil.format_date(when)
    facility["system_count"] = int(row["systems"])
    facility["systems_out_of_service"] = int(row["systems_out"])
    facility["open_work_count"] = int(row["open_work"])
    facility["overdue_work_count"] = int(row["overdue_work"])
    facility["inspection_count"] = int(row["inspections"])
    facility["last_fire_pass_on"] = row["last_fire_pass_on"]
    return facility


def create_facility(
    store: Store,
    actor: str,
    code: str,
    *,
    name: str,
    kind: str,
    zone_code: str | None = None,
    status: str = "open",
    capacity: int = 0,
    opened_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code, clean_name = code_and_name(code, "facility", name)
    clean_kind = validation.require_choice(kind, "kind", vocab.FACILITY_KINDS)
    clean_status = validation.require_choice(status, "status", vocab.FACILITY_STATUSES)
    clean_capacity = validation.require_int(
        capacity, "capacity", minimum=0, maximum=vocab.MAX_CAPACITY
    )
    opened = require_not_future(parse_day(opened_on, "opened_on"), "opened_on")
    clean_notes, stamp = notes_and_stamp(notes)
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code) if zone_code else None
        records.ensure_code_available(
            store.conn, "facilities", clean_code, "facility", "duplicate_facility_code"
        )
        store.insert_audited(
            actor,
            "create",
            "facility",
            "INSERT INTO facilities(code, name, kind, zone_id, status, capacity, "
            "opened_on, notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                clean_name,
                clean_kind,
                zone_pk,
                clean_status,
                clean_capacity,
                timeutil.format_date(opened),
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "kind": clean_kind, "status": clean_status},
        )
    return get_facility(store.conn, clean_code)


def list_facilities(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    kind: str | None = None,
    zone_code: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clause, values = where_clause(
        (
            ("f.status = ?", validation.optional_choice(status, "status", vocab.FACILITY_STATUSES)),
            ("f.kind = ?", validation.optional_choice(kind, "kind", vocab.FACILITY_KINDS)),
            ("f.zone_id = ?", zones.zone_id(conn, zone_code) if zone_code else None),
            (
                "(f.code LIKE ? ESCAPE '\\' OR f.name LIKE ? ESCAPE '\\')",
                validation.search_pattern(search),
            ),
        )
    )
    return records.list_rows(
        conn, _FACILITY_SELECT + clause + "ORDER BY f.code", values, _FACILITY_FIELDS
    )


def set_facility_status(
    store: Store, actor: str, code: str, *, status: str, reason: str = ""
) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab.FACILITY_STATUSES)
    clean_reason = validation.optional_text(reason, "reason", max_length=200)
    with store.write_transaction():
        facility = get_facility(store.conn, code)
        if facility["status"] == clean_status and not clean_reason:
            raise ValidationError(
                f"facility {facility['code']} is already {clean_status}", code="status_unchanged"
            )
        pk = records.record_id(facility)
        if clean_status == "open" and fire_hold_open(store.conn, pk):
            raise ConflictError(
                "facility stays closed until a fire inspection passes", code="facility_fire_hold"
            )
        if clean_status == "open" and critical_failure_open(store.conn, pk):
            raise ConflictError(
                "facility stays restricted while a critical system is out of service",
                code="facility_critical_hold",
            )
        apply_facility_status(store, actor, facility, clean_status, clean_reason)
    return get_facility(store.conn, code)


def update_facility(
    store: Store,
    actor: str,
    code: str,
    *,
    name: str | None = None,
    capacity: int | None = None,
    zone_code: str | None = None,
    clear_zone: bool = False,
    notes: str | None = None,
) -> dict[str, object]:
    if name is None and capacity is None and zone_code is None and not clear_zone and notes is None:
        raise ValidationError("nothing to update", code="missing_field")
    if zone_code and clear_zone:
        raise ValidationError("pass either --zone or --clear-zone", code="conflicting_fields")
    with store.write_transaction():
        facility = get_facility(store.conn, code)
        assignments: list[str] = []
        values: list[object] = []
        if name is not None:
            assignments.append("name = ?")
            values.append(validation.require_text(name, "name", max_length=160))
        if capacity is not None:
            assignments.append("capacity = ?")
            values.append(
                validation.require_int(capacity, "capacity", minimum=0, maximum=vocab.MAX_CAPACITY)
            )
        if zone_code is not None:
            assignments.append("zone_id = ?")
            values.append(zones.zone_id(store.conn, zone_code))
        if clear_zone:
            assignments.append("zone_id = NULL")
        if notes is not None:
            assignments.append("notes = ?")
            values.append(validation.optional_text(notes, "notes"))
        assignments.append("updated_at = ?")
        values.extend([timeutil.now_stamp(), facility["id"]])
        store.execute_audited(
            actor,
            "update",
            "facility",
            records.record_id(facility),
            f"UPDATE facilities SET {', '.join(assignments)} WHERE id = ?",
            tuple(values),
            {"code": code},
        )
    return get_facility(store.conn, code)
