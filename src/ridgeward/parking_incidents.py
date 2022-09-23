"""Lot incidents and tow records.

An incident is something wrong in a lot -- an abandoned car, a
blocked lane, a break-in -- recorded against the lot and, when a
vehicle is involved, its plate. Resolving it states what was done;
towing it names the tow company and the exact-cent fee, and when
the towed plate is still scanned inside that lot, the tow closes
the entry in the same transaction, so occupancy never counts a car
already on the back of a truck.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation
from ridgeward.errors import StateTransitionError, ValidationError
from ridgeward.parking_common import (
    clean_notes,
    clean_plate,
    create_coded,
    moment,
    require_reason,
    window_params,
)
from ridgeward.parking_lots import get_lot
from ridgeward.store import Store
from ridgeward.vocab_parking import (
    INCIDENT_KINDS,
    INCIDENT_OUTCOMES,
    INCIDENT_SEVERITIES,
    INCIDENT_STATUSES,
    MAX_TOW_FEE_CENTS,
)

_INCIDENT_SELECT = (
    "SELECT i.*, l.code AS lot_code, e.code AS entry_code "
    "FROM parking_incidents i JOIN parking_lots l ON l.id = i.lot_id "
    "LEFT JOIN parking_entries e ON e.id = i.entry_id "
)
_INCIDENT_FIELDS_TEXT = (
    "id code lot_code entry_code plate kind severity status occurred_at "
    "description tow_company tow_fee_cents resolved_at resolution notes"
)
_INCIDENT_FIELDS: tuple[str, ...] = tuple(_INCIDENT_FIELDS_TEXT.split())


def get_incident(conn: sqlite3.Connection, code: str) -> dict[str, object]:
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
    occurred = moment(occurred_at, "occurred_at")
    with store.write_transaction():
        lot = get_lot(store.conn, lot_code)
        create_coded(
            store,
            actor,
            table="parking_incidents",
            entity="parking_incident",
            label="parking incident",
            duplicate_code="duplicate_incident_code",
            code=clean_code,
            sql=(
                "INSERT INTO parking_incidents(code, lot_id, plate, kind, severity, "
                "status, occurred_at, description, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?)"
            ),
            values=(
                clean_code,
                records.record_id(lot),
                clean_plate_value,
                clean_kind,
                clean_severity,
                timeutil.format_datetime(occurred),
                validation.require_text(description, "description", max_length=500),
                clean_notes(notes),
            ),
        )
    return get_incident(store.conn, clean_code)


def list_incidents(
    conn: sqlite3.Connection,
    *,
    lot_code: str | None = None,
    status: str | None = None,
    kind: str | None = None,
    severity: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    lot_pk = records.record_id(get_lot(conn, lot_code)) if lot_code else None
    keys = (
        lot_pk,
        validation.optional_choice(status, "status", INCIDENT_STATUSES),
        validation.optional_choice(kind, "kind", INCIDENT_KINDS),
        validation.optional_choice(severity, "severity", INCIDENT_SEVERITIES),
    )
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _INCIDENT_SELECT + "WHERE (? IS NULL OR i.lot_id = ?) AND (? IS NULL OR i.status = ?) "
        "AND (? IS NULL OR i.kind = ?) AND (? IS NULL OR i.severity = ?) "
        "AND (? IS NULL OR date(i.occurred_at) >= ?) "
        "AND (? IS NULL OR date(i.occurred_at) <= ?) "
        "AND (? IS NULL OR i.code LIKE ? ESCAPE '\\' OR i.plate LIKE ? ESCAPE '\\' "
        "OR i.description LIKE ? ESCAPE '\\') "
        "ORDER BY i.occurred_at, i.code",
        (*window_params(keys, from_on, to_on), pattern, pattern, pattern, pattern),
    ).fetchall()
    return [records.row_dict(row, _INCIDENT_FIELDS) for row in rows]


def resolve_incident(
    store: Store,
    actor: str,
    code: str,
    *,
    outcome: str,
    resolution: str | None = None,
    resolved_at: str | None = None,
    tow_company: str | None = None,
    tow_fee_cents: int = 0,
) -> dict[str, object]:
    """Resolve an open incident, or tow the vehicle it names.

    A tow names its company and fee and closes the matching inside
    entry at the tow moment with no exit fee: the tow fee is the
    charge, and billing hourly rent on a car the mountain removed
    would double-count the same afternoon.
    """
    clean_outcome = validation.require_choice(outcome, "outcome", INCIDENT_OUTCOMES)
    clean_resolution = require_reason(resolution, "resolve an incident")
    resolved = moment(resolved_at, "resolved_at")
    fee = validation.require_int(
        tow_fee_cents, "tow_fee_cents", minimum=0, maximum=MAX_TOW_FEE_CENTS
    )
    company = validation.optional_text(tow_company, "tow_company", max_length=160)
    if clean_outcome == "towed" and not company:
        raise ValidationError("a tow requires --tow-company", code="tow_company_required")
    if clean_outcome == "resolved" and (company or fee):
        raise ValidationError(
            "tow company and fee belong to a tow outcome", code="tow_fields_on_resolve"
        )
    with store.write_transaction():
        incident = get_incident(store.conn, code)
        if incident["status"] != "open":
            raise StateTransitionError(
                f"parking incident {incident['code']} is {incident['status']}, not open"
            )
        occurred = timeutil.parse_stored_datetime(str(incident["occurred_at"]))
        if resolved < occurred:
            raise ValidationError(
                "resolved_at must not be before occurred_at", code="invalid_resolution_time"
            )
        entry_pk: int | None = None
        if clean_outcome == "towed" and incident["plate"]:
            entry = store.conn.execute(
                "SELECT e.id AS entry_pk, e.code AS entry_code, e.entered_at AS entered_at "
                "FROM parking_entries e JOIN parking_lots l ON l.id = e.lot_id "
                "WHERE l.code = ? AND e.plate = ? AND e.status = 'inside' "
                "ORDER BY e.code LIMIT 1",
                (incident["lot_code"], incident["plate"]),
            ).fetchone()
            if entry is not None:
                entered = timeutil.parse_stored_datetime(str(entry["entered_at"]))
                duration = max(0, int((resolved - entered).total_seconds()) // 60)
                entry_pk = int(entry["entry_pk"])
                store.conn.execute(
                    "UPDATE parking_entries SET status = 'towed', exited_at = ?, "
                    "duration_minutes = ?, updated_at = ? WHERE id = ?",
                    (timeutil.format_datetime(resolved), duration, timeutil.now_stamp(), entry_pk),
                )
                store.audit(
                    actor,
                    "tow",
                    "parking_entry",
                    entry_pk,
                    {"code": entry["entry_code"], "incident": incident["code"]},
                )
        store.conn.execute(
            "UPDATE parking_incidents SET status = ?, entry_id = ?, tow_company = ?, "
            "tow_fee_cents = ?, resolved_at = ?, resolution = ?, updated_at = ? "
            "WHERE id = ?",
            (
                clean_outcome,
                entry_pk,
                company,
                fee,
                timeutil.format_datetime(resolved),
                clean_resolution,
                timeutil.now_stamp(),
                incident["id"],
            ),
        )
        store.audit(
            actor,
            "resolve",
            "parking_incident",
            records.record_id(incident),
            {
                "code": incident["code"],
                "outcome": clean_outcome,
                "tow_fee_cents": fee,
                "resolution": clean_resolution,
            },
        )
    return get_incident(store.conn, code)
