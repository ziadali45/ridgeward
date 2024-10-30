"""Lot incidents and tow records.

An incident is something wrong in a lot -- an abandoned car, a
blocked lane, a break-in -- recorded against the lot and, when a
vehicle is involved, its plate. Resolution and towing live in
``parking_incident_resolution``.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.parking_common import clean_plate
from ridgeward.parking_lots import get_lot
from ridgeward.register_incidents import incident_listing
from ridgeward.store import Store
from ridgeward.vocab_parking import (
    INCIDENT_KINDS,
    INCIDENT_SEVERITIES,
    INCIDENT_STATUSES,
)

_INCIDENT_SELECT = (
    "SELECT i.*, l.code AS lot_code, e.code AS entry_code "
    "FROM parking_incidents i JOIN parking_lots l ON l.id = i.lot_id "
    "LEFT JOIN parking_entries e ON e.id = i.entry_id "
)
_INCIDENT_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code lot_code entry_code plate kind severity status occurred_at "
    "description tow_company tow_fee_cents resolved_at resolution notes"
)


def get_incident(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn,
        _INCIDENT_SELECT + "WHERE i.code = ?",
        code,
        "parking incident",
        "incident_not_found",
    )
    return records.row_dict(row, _INCIDENT_FIELDS)


def create_incident(
    store: Store,
    actor: str,
    *,
    code: str,
    lot_code: str,
    kind: str,
    description: str,
    plate: str | None = None,
    severity: str = "minor",
    occurred_at: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "incident code")
    clean_kind = validation.require_choice(kind, "kind", INCIDENT_KINDS)
    clean_severity = validation.require_choice(severity, "severity", INCIDENT_SEVERITIES)
    clean_plate_value = clean_plate(plate) if plate else ""
    occurred = dc.moment(occurred_at, "occurred_at")
    with store.write_transaction():
        lot = get_lot(store.conn, lot_code)
        dc.create_coded(
            store,
            actor,
            table="parking_incidents",
            entity="parking_incident",
            label="parking incident",
            duplicate_code="duplicate_incident_code",
            code=clean_code,
            columns="code lot_id plate kind severity status occurred_at description notes",
            literals={"status": "open"},
            values=(
                clean_code,
                records.record_id(lot),
                clean_plate_value,
                clean_kind,
                clean_severity,
                timeutil.format_datetime(occurred),
                validation.require_text(description, "description", max_length=500),
                dc.clean_notes(notes),
            ),
        )
    return get_incident(store.conn, clean_code)


def _status_filter(kw: dict[str, object]) -> tuple[tuple[str, object], ...]:
    status = kw.get("status")
    cleaned = validation.optional_choice(
        status if isinstance(status, str) else None, "status", INCIDENT_STATUSES
    )
    return (("i.status", cleaned),)


list_incidents = incident_listing(
    _INCIDENT_SELECT,
    _INCIDENT_FIELDS,
    parent_param="lot_code",
    parent_column="i.lot_id",
    parent_getter=get_lot,
    kinds=INCIDENT_KINDS,
    severities=INCIDENT_SEVERITIES,
    extra=_status_filter,
    extra_defaults={"status": None},
    search_columns=("i.code", "i.plate", "i.description"),
)
