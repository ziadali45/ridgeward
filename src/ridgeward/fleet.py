"""Snowcat and vehicle fleet: maintenance scheduling and fuel logs.

Odometer readings only move forward. A maintenance record is scheduled
against a date, an odometer reading, or both, and completing it records
the exact cost in USD cents. Overdue safety checks surface in the due
report instead of being silently rescheduled.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab
from ridgeward.declared_creates import creator
from ridgeward.errors import ConflictError
from ridgeward.register_lists import listing
from ridgeward.store import Store

_VEHICLE_FIELDS_TEXT = "id code name kind status odometer_km engine_hours acquired_on notes"
_VEHICLE_FIELDS: tuple[str, ...] = tuple(_VEHICLE_FIELDS_TEXT.split())


get_vehicle = records.code_getter(
    "SELECT * FROM vehicles WHERE code = ?", _VEHICLE_FIELDS, "vehicle", "vehicle_not_found"
)


create_vehicle = creator(
    "vehicles",
    "vehicle",
    "vehicle",
    "duplicate_vehicle_code",
    get_vehicle,
    (
        ("code", validation.code_field("vehicle code")),
        ("name", validation.text("name", 120)),
        ("kind", validation.choice("kind", vocab.VEHICLE_KINDS)),
        ("status", validation.choice("status", vocab.VEHICLE_STATUSES), "in_service"),
        ("odometer_km", validation.bounded("odometer_km", 10_000_000), 0),
        ("engine_hours", validation.bounded("engine_hours", 1_000_000), 0),
        (
            "acquired_on",
            lambda v: timeutil.format_date(timeutil.parse_date(v, "acquired_on")) if v else None,
            None,
        ),
        ("notes", validation.optional("notes"), ""),
    ),
    "code name kind status odometer_km engine_hours acquired_on notes",
    detail=lambda c: {"code": c["code"], "kind": c["kind"]},
)


def _vehicle_guard(store: Store, vehicle: dict[str, object], status: str) -> None:
    if vehicle["status"] == "retired" and status != "retired":
        raise ConflictError(
            f"vehicle {vehicle['code']} is retired and cannot return to service",
            code="vehicle_retired",
        )
    if status == "in_service":
        from ridgeward import fleet_common

        fleet_common.require_in_service_gate(store.conn, vehicle)


set_vehicle_status = records.status_setter(
    get_vehicle,
    vocab.VEHICLE_STATUSES,
    "vehicles",
    "vehicle",
    "vehicle",
    guard=_vehicle_guard,
)


list_vehicles = listing(
    "SELECT * FROM vehicles ",
    _VEHICLE_FIELDS,
    (("status", "status", vocab.VEHICLE_STATUSES), ("kind", "kind", vocab.VEHICLE_KINDS)),
    search_columns=(),
    order_by="code",
)
