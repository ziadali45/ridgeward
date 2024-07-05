"""Facility status changes and updates.

Split from ``facilities``: setting status and updating a
facility record; registration stays in facilities and hold
rules in facility_holds."""

from __future__ import annotations

from ridgeward import records, timeutil, validation, zones
from ridgeward import vocab_facilities as vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.facilities import get_facility
from ridgeward.facility_holds import (
    apply_facility_status,
    critical_failure_open,
    fire_hold_open,
)
from ridgeward.store import Store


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
