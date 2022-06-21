"""Building systems and their service records.

Due dates derive from the latest passing service, falling back to the
install date; a failed service never advances the schedule. Failing a
critical system restricts the facility through
:mod:`ridgeward.facilities`, which owns the hold rules.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from ridgeward import facilities, members, records, timeutil, validation
from ridgeward import vocab_facilities as vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_SYSTEM_SELECT = (
    "SELECT s.*, f.code AS facility_code, "
    "(SELECT MAX(sv.on_date) FROM system_services sv "
    " WHERE sv.system_id = s.id AND sv.result = 'passed') AS last_serviced_on "
    "FROM building_systems s JOIN facilities f ON f.id = s.facility_id "
)
_SYSTEM_FIELDS = (
    "id",
    "code",
    "facility_code",
    "kind",
    "installed_on",
    "service_interval_days",
    "status",
    "last_serviced_on",
    "notes",
)


def _enrich_system(system: dict[str, object], as_of: date) -> dict[str, object]:
    base = system["last_serviced_on"] or system["installed_on"]
    next_due = timeutil.parse_stored_date(str(base)) + timedelta(
        days=int(str(system["service_interval_days"]))
    )
    system["next_due_on"] = timeutil.format_date(next_due)
    system["critical"] = system["kind"] in vocab.CRITICAL_SYSTEM_KINDS
    system["days_until_due"] = (next_due - as_of).days
    system["overdue"] = system["status"] != "retired" and next_due < as_of
    return system


def get_system(
    conn: sqlite3.Connection, code: str, *, as_of: str | None = None
) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _SYSTEM_SELECT + "WHERE s.code = ?", code, "building system", "system_not_found"
    )
    return _enrich_system(
        records.row_dict(row, _SYSTEM_FIELDS), facilities.parse_day(as_of, "as_of")
    )


def create_system(
    store: Store,
    actor: str,
    code: str,
    *,
    facility_code: str,
    kind: str,
    installed_on: str,
    service_interval_days: int,
    status: str = "operational",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "system code")
    clean_kind = validation.require_choice(kind, "kind", vocab.SYSTEM_KINDS)
    clean_status = validation.require_choice(status, "status", vocab.SYSTEM_STATUSES)
    interval = validation.require_int(
        service_interval_days,
        "service_interval_days",
        minimum=vocab.MIN_SERVICE_INTERVAL_DAYS,
        maximum=vocab.MAX_SERVICE_INTERVAL_DAYS,
    )
    installed = facilities.require_not_future(
        timeutil.parse_date(installed_on, "installed_on"), "installed_on"
    )
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        facility = facilities.get_facility(store.conn, facility_code)
        if timeutil.parse_stored_date(str(facility["opened_on"])) > installed:
            raise ValidationError(
                "installed_on must not precede the facility opened_on",
                code="installed_before_opened",
            )
        records.ensure_code_available(
            store.conn, "building_systems", clean_code, "building system", "duplicate_system_code"
        )
        store.insert_audited(
            actor,
            "create",
            "building_system",
            "INSERT INTO building_systems(code, facility_id, kind, installed_on, "
            "service_interval_days, status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                facility["id"],
                clean_kind,
                timeutil.format_date(installed),
                interval,
                clean_status,
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "facility": facility["code"]},
        )
        if clean_status == "out_of_service" and clean_kind in vocab.CRITICAL_SYSTEM_KINDS:
            _restrict(store, actor, facility)
    return get_system(store.conn, clean_code)


def _restrict(store: Store, actor: str, facility: dict[str, object]) -> None:
    if facility["status"] == "open":
        facilities.apply_facility_status(
            store, actor, facility, "restricted", vocab.RESTRICTION_CRITICAL_SYSTEM
        )


def list_systems(
    conn: sqlite3.Connection,
    *,
    facility_code: str | None = None,
    kind: str | None = None,
    status: str | None = None,
    as_of: str | None = None,
) -> list[dict[str, object]]:
    clean_kind = validation.optional_choice(kind, "kind", vocab.SYSTEM_KINDS)
    clean_status = validation.optional_choice(status, "status", vocab.SYSTEM_STATUSES)
    facility_pk = facilities.facility_id(conn, facility_code) if facility_code else None
    when = facilities.parse_day(as_of, "as_of")
    rows = records.list_rows(
        conn,
        _SYSTEM_SELECT + "WHERE (? IS NULL OR s.facility_id = ?) AND (? IS NULL OR s.kind = ?) "
        "AND (? IS NULL OR s.status = ?) ORDER BY f.code, s.code",
        (facility_pk, facility_pk, clean_kind, clean_kind, clean_status, clean_status),
        _SYSTEM_FIELDS,
    )
    return [_enrich_system(row, when) for row in rows]


def record_service(
    store: Store,
    actor: str,
    *,
    system_code: str,
    on_date: str | None = None,
    result: str,
    member_code: str | None = None,
    contractor_code: str | None = None,
    cost_cents: int = 0,
    notes: str = "",
) -> dict[str, object]:
    from ridgeward import facility_contractors

    clean_result = validation.require_choice(result, "result", vocab.SERVICE_RESULTS)
    cost = validation.require_int(cost_cents, "cost_cents", minimum=0, maximum=vocab.MAX_COST_CENTS)
    serviced = facilities.require_not_future(facilities.parse_day(on_date, "on_date"), "on_date")
    if bool(member_code) == bool(contractor_code):
        raise ValidationError(
            "name exactly one of --member or --contractor", code="conflicting_fields"
        )
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        system = get_system(store.conn, system_code)
        if system["status"] == "retired":
            raise ConflictError(f"system {system['code']} is retired", code="system_retired")
        if serviced < timeutil.parse_stored_date(str(system["installed_on"])):
            raise ValidationError(
                "on_date must not precede installed_on", code="service_before_installed"
            )
        member_pk = members.member_id(store.conn, member_code) if member_code else None
        contractor_pk = None
        if contractor_code:
            contractor = facility_contractors.require_usable_contractor(
                store.conn, contractor_code, serviced
            )
            contractor_pk = records.record_id(contractor)
        service_id = store.insert_audited(
            actor,
            "create",
            "system_service",
            "INSERT INTO system_services(system_id, member_id, contractor_id, on_date, "
            "result, cost_cents, notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                system["id"],
                member_pk,
                contractor_pk,
                timeutil.format_date(serviced),
                clean_result,
                cost,
                clean_notes,
                stamp,
                stamp,
            ),
            {"system": system["code"], "result": clean_result},
        )
        new_status = "operational" if clean_result == "passed" else "out_of_service"
        store.conn.execute(
            "UPDATE building_systems SET status = ?, updated_at = ? WHERE id = ?",
            (new_status, stamp, system["id"]),
        )
        facility = facilities.get_facility(store.conn, str(system["facility_code"]))
        if clean_result == "failed" and system["kind"] in vocab.CRITICAL_SYSTEM_KINDS:
            _restrict(store, actor, facility)
        else:
            facilities.refresh_facility_hold(store, actor, records.record_id(facility))
        facility_after = facilities.get_facility(store.conn, str(system["facility_code"]))
    updated = get_system(store.conn, system_code, as_of=timeutil.format_date(serviced))
    return {
        "id": service_id,
        "system_code": system["code"],
        "facility_code": system["facility_code"],
        "facility_status": facility_after["status"],
        "on_date": timeutil.format_date(serviced),
        "result": clean_result,
        "cost_cents": cost,
        "member_code": member_code.upper() if member_code else None,
        "contractor_code": contractor_code.upper() if contractor_code else None,
        "system_status": updated["status"],
        "last_serviced_on": updated["last_serviced_on"],
        "next_due_on": updated["next_due_on"],
        "notes": clean_notes,
    }


def overdue_services(
    conn: sqlite3.Connection, *, as_of: str | None = None, facility_code: str | None = None
) -> list[dict[str, object]]:
    when = facilities.parse_day(as_of, "as_of")
    systems = list_systems(conn, facility_code=facility_code, as_of=timeutil.format_date(when))
    overdue = []
    for system in systems:
        if system["overdue"]:
            system["days_overdue"] = -int(str(system["days_until_due"]))
            overdue.append(system)
    overdue.sort(key=lambda row: (str(row["next_due_on"]), str(row["code"])))
    return overdue
