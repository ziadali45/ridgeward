"""Parking entries and exits: plate scans against live occupancy.

An entry scan needs an open lot with a free space of the kind the
vehicle takes -- an EV bay does not absorb a standard car overflow,
and a standard bay does not absorb an EV -- and the plate must not
already be inside anywhere on the mountain. A permit covering the
plate, the lot, and the entry date is bound to the entry at scan
time, so a later refund or expiry cannot rewrite a stay already
under way. The exit settles exact cents: hourly base past grace,
overstay per started hour past max stay, or the flat lost-ticket
fee in place of the base.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError, StateTransitionError, ValidationError
from ridgeward.parking_common import (
    clean_notes,
    clean_plate,
    create_coded,
    exit_charges,
    list_params,
    moment,
    num,
)
from ridgeward.parking_lots import get_lot
from ridgeward.store import Store
from ridgeward.vocab_parking import ENTRY_STATUSES, SPACE_KINDS

_ENTRY_SELECT = (
    "SELECT e.*, l.code AS lot_code, p.code AS permit_code "
    "FROM parking_entries e JOIN parking_lots l ON l.id = e.lot_id "
    "LEFT JOIN parking_permits p ON p.id = e.permit_id "
)
_ENTRY_FIELDS_TEXT = (
    "id code lot_code permit_code plate space_kind status entered_at "
    "exited_at duration_minutes base_cents overstay_minutes "
    "overstay_hours overstay_cents lost_ticket lost_ticket_cents "
    "fee_cents notes"
)
_ENTRY_FIELDS: tuple[str, ...] = tuple(_ENTRY_FIELDS_TEXT.split())


def _entry_dict(row: sqlite3.Row) -> dict[str, object]:
    entry = records.row_dict(row, _ENTRY_FIELDS)
    entry["lost_ticket"] = bool(entry["lost_ticket"])
    entry["permit_covered"] = entry["permit_code"] is not None
    return entry


def get_entry(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _ENTRY_SELECT + "WHERE e.code = ?", code, "parking entry", "entry_not_found"
    )
    return _entry_dict(row)


def _covering_permit(
    conn: sqlite3.Connection, plate: str, lot_pk: int, on: date
) -> sqlite3.Row | None:
    """The permit covering this plate at this lot on this date.

    A lot-bound permit wins over an all-lots one, and the permit
    expiring soonest wins next, so the scan consumes the narrowest
    access the driver holds.
    """
    day = timeutil.format_date(on)
    row: sqlite3.Row | None = conn.execute(
        "SELECT id, code FROM parking_permits WHERE plate = ? "
        "AND status = 'active' AND valid_from <= ? AND valid_until >= ? "
        "AND (lot_id IS NULL OR lot_id = ?) "
        "ORDER BY (lot_id IS NULL), valid_until, code LIMIT 1",
        (plate, day, day, lot_pk),
    ).fetchone()
    return row


def _check_space(lot: dict[str, object], space_kind: str) -> None:
    if lot["is_full"]:
        raise ConflictError(
            f"lot {lot['code']} is full at {lot['occupancy']} of {lot['capacity']}",
            code="lot_full",
        )
    free_field = {
        "standard": None,
        "ev": "ev_free",
        "accessible": "accessible_free",
    }[space_kind]
    if free_field is not None and num(lot, free_field) <= 0:
        raise ConflictError(
            f"lot {lot['code']} has no free {space_kind} space",
            code=f"{space_kind}_spaces_full",
        )
    if space_kind == "standard":
        standard_free = num(lot, "standard_spaces") - num(lot, "standard_inside")
        if standard_free <= 0:
            raise ConflictError(
                f"lot {lot['code']} has no free standard space",
                code="standard_spaces_full",
            )


def create_entry(
    store: Store,
    actor: str,
    *,
    code: str,
    lot_code: str,
    plate: str,
    space_kind: str = "standard",
    entered_at: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "entry code")
    clean_plate_value = clean_plate(plate)
    clean_space = validation.require_choice(space_kind, "space_kind", SPACE_KINDS)
    entered = moment(entered_at, "entered_at")
    with store.write_transaction():
        lot = get_lot(store.conn, lot_code)
        if lot["status"] != "open":
            raise ConflictError(
                f"lot {lot['code']} is {lot['status']} and takes no entries",
                code="lot_not_open",
            )
        _check_space(lot, clean_space)
        inside = store.conn.execute(
            "SELECT e.code AS entry_code, l.code AS lot_code FROM parking_entries e "
            "JOIN parking_lots l ON l.id = e.lot_id "
            "WHERE e.plate = ? AND e.status = 'inside' ORDER BY e.code LIMIT 1",
            (clean_plate_value,),
        ).fetchone()
        if inside is not None:
            raise ConflictError(
                f"plate {clean_plate_value} is already inside lot "
                f"{inside['lot_code']} on entry {inside['entry_code']}",
                code="vehicle_already_inside",
            )
        permit = _covering_permit(
            store.conn, clean_plate_value, records.record_id(lot), entered.date()
        )
        create_coded(
            store,
            actor,
            table="parking_entries",
            entity="parking_entry",
            label="parking entry",
            duplicate_code="duplicate_entry_code",
            code=clean_code,
            sql=(
                "INSERT INTO parking_entries(code, lot_id, permit_id, plate, "
                "space_kind, status, entered_at, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, 'inside', ?, ?, ?, ?)"
            ),
            values=(
                clean_code,
                records.record_id(lot),
                int(permit["id"]) if permit is not None else None,
                clean_plate_value,
                clean_space,
                timeutil.format_datetime(entered),
                clean_notes(notes),
            ),
        )
    return get_entry(store.conn, clean_code)


def list_entries(
    conn: sqlite3.Connection,
    *,
    lot_code: str | None = None,
    status: str | None = None,
    plate: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", ENTRY_STATUSES)
    lot_pk = records.record_id(get_lot(conn, lot_code)) if lot_code else None
    clean_plate_value = clean_plate(plate) if plate else None
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _ENTRY_SELECT + "WHERE (? IS NULL OR e.lot_id = ?) AND (? IS NULL OR e.status = ?) "
        "AND (? IS NULL OR e.plate = ?) "
        "AND (? IS NULL OR date(e.entered_at) >= ?) "
        "AND (? IS NULL OR date(e.entered_at) <= ?) "
        "AND (? IS NULL OR e.code LIKE ? ESCAPE '\\' OR e.plate LIKE ? ESCAPE '\\') "
        "ORDER BY e.entered_at, e.code",
        (
            *list_params((lot_pk, clean_status, clean_plate_value), from_on, to_on),
            pattern,
            pattern,
            pattern,
        ),
    ).fetchall()
    return [_entry_dict(row) for row in rows]


def exit_entry(
    store: Store,
    actor: str,
    code: str,
    *,
    exited_at: str | None = None,
    lost_ticket: bool = False,
) -> dict[str, object]:
    """Scan a vehicle out and settle its exact-cent charge.

    Exits are allowed from a closed or maintenance lot: closing
    stops arrivals, it never traps the cars already parked. The
    charge is computed from the lot's current rates and the permit
    bound at entry, then stored on the entry so revenue reports
    read what was charged, not what rates say later.
    """
    exited = moment(exited_at, "exited_at")
    with store.write_transaction():
        entry = get_entry(store.conn, code)
        if entry["status"] != "inside":
            raise StateTransitionError(
                f"parking entry {entry['code']} is {entry['status']}, not inside"
            )
        entered = timeutil.parse_stored_datetime(str(entry["entered_at"]))
        if exited < entered:
            raise ValidationError(
                f"exited_at {timeutil.format_datetime(exited)} is before entered_at "
                f"{entry['entered_at']}",
                code="invalid_exit_time",
            )
        lot = get_lot(store.conn, str(entry["lot_code"]))
        duration = int((exited - entered).total_seconds()) // 60
        charges = exit_charges(
            duration_minutes=duration,
            hourly_cents=num(lot, "hourly_cents"),
            grace_minutes=num(lot, "grace_minutes"),
            max_stay_minutes=num(lot, "max_stay_minutes"),
            overstay_cents_per_hour=num(lot, "overstay_cents_per_hour"),
            lost_ticket_fee_cents=num(lot, "lost_ticket_fee_cents"),
            permit_covered=bool(entry["permit_covered"]),
            lost_ticket=lost_ticket,
        )
        store.conn.execute(
            "UPDATE parking_entries SET status = 'exited', exited_at = ?, "
            "duration_minutes = ?, base_cents = ?, overstay_minutes = ?, "
            "overstay_hours = ?, overstay_cents = ?, lost_ticket = ?, "
            "lost_ticket_cents = ?, fee_cents = ?, updated_at = ? WHERE id = ?",
            (
                timeutil.format_datetime(exited),
                duration,
                charges["base_cents"],
                charges["overstay_minutes"],
                charges["overstay_hours"],
                charges["overstay_cents"],
                1 if lost_ticket else 0,
                charges["lost_ticket_cents"],
                charges["fee_cents"],
                timeutil.now_stamp(),
                entry["id"],
            ),
        )
        store.audit(
            actor,
            "exit",
            "parking_entry",
            records.record_id(entry),
            {
                "code": entry["code"],
                "plate": entry["plate"],
                "fee_cents": charges["fee_cents"],
                "lost_ticket": lost_ticket,
            },
        )
    return get_entry(store.conn, code)
