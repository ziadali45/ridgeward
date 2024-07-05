"""Building-system service records and the overdue report.

Recording a service moves the system: a pass returns it to
operational and advances the due schedule, a failure takes it
out of service and, for a critical kind, restricts the
facility through :mod:`ridgeward.facilities`. The system
register itself stays in ``building_systems``.
"""

from __future__ import annotations

from ridgeward import (
    facilities,
    facility_contractors,
    facility_holds,
    members,
    records,
    timeutil,
    validation,
)
from ridgeward import vocab_facilities as vocab
from ridgeward.building_systems import _restrict, get_system, list_systems
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store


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
    clean_result = validation.require_choice(result, "result", vocab.SERVICE_RESULTS)
    cost = validation.require_int(cost_cents, "cost_cents", minimum=0, maximum=vocab.MAX_COST_CENTS)
    serviced = facilities.require_not_future(facilities.parse_day(on_date, "on_date"), "on_date")
    if bool(member_code) == bool(contractor_code):
        raise ValidationError(
            "name exactly one of --member or --contractor", code="conflicting_fields"
        )
    clean_notes, stamp = facilities.notes_and_stamp(notes)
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
        service_id = store.insert_stamped(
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
            ),
            {"system": system["code"], "result": clean_result},
            stamp=stamp,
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
            facility_holds.refresh_facility_hold(store, actor, records.record_id(facility))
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
    conn: records.Connection, *, as_of: str | None = None, facility_code: str | None = None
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
