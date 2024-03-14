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
from datetime import date

from ridgeward import records, timeutil, validation, zones
from ridgeward import vocab_facilities as vocab
from ridgeward.declared_creates import creator
from ridgeward.errors import ValidationError
from ridgeward.register_lists import listing
from ridgeward.store import Store

_FACILITY_SELECT = (
    "SELECT f.*, z.code AS zone_code FROM facilities f LEFT JOIN zones z ON z.id = f.zone_id "
)
_FACILITY_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code name kind status status_reason capacity zone_code opened_on notes"
)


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


def get_facility(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _FACILITY_SELECT + "WHERE f.code = ?", code, "facility", "facility_not_found"
    )
    return records.row_dict(row, _FACILITY_FIELDS)


def facility_id(conn: records.Connection, code: str) -> int:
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


def critical_failure_open(conn: records.Connection, facility_pk: int) -> bool:
    kinds = ",".join("?" for _ in vocab.CRITICAL_SYSTEM_KINDS)
    row = conn.execute(
        f"SELECT COUNT(*) AS n FROM building_systems WHERE facility_id = ? "
        f"AND status = 'out_of_service' AND kind IN ({kinds})",
        (facility_pk, *vocab.CRITICAL_SYSTEM_KINDS),
    ).fetchone()
    return int(row["n"]) > 0


def fire_hold_open(conn: records.Connection, facility_pk: int) -> bool:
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
    conn: records.Connection, code: str, *, as_of: str | None = None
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


create_facility = creator(
    "facilities",
    "facility",
    "facility",
    "duplicate_facility_code",
    get_facility,
    (
        ("code", validation.code_field("facility code")),
        ("name", validation.text("name", 160)),
        ("kind", validation.choice("kind", vocab.FACILITY_KINDS)),
        ("status", validation.choice("status", vocab.FACILITY_STATUSES), "open"),
        ("capacity", validation.bounded("capacity", vocab.MAX_CAPACITY), 0),
        (
            "opened_on",
            lambda v: timeutil.format_date(
                require_not_future(parse_day(v, "opened_on"), "opened_on")
            ),
            None,
        ),
        ("notes", validation.optional("notes"), ""),
        ("zone_code", None, None),
    ),
    "code name kind zone_id status capacity opened_on notes",
    prepare=zones.zone_prepare,
    detail=lambda c: {"code": c["code"], "kind": c["kind"], "status": c["status"]},
)


list_facilities = listing(
    _FACILITY_SELECT,
    _FACILITY_FIELDS,
    (
        ("status", "f.status", vocab.FACILITY_STATUSES),
        ("kind", "f.kind", vocab.FACILITY_KINDS),
        ("zone_code", "f.zone_id", lambda conn, v: zones.zone_id(conn, str(v)) if v else None),
    ),
)
