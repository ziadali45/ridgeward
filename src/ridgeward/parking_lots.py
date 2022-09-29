"""Parking lots: capacity, space mix, rates, and live occupancy.

A lot sits in a zone with a capacity that EV and accessible spaces
are subsets of, never additions to: a 100-space lot with 10 EV and
5 accessible spaces holds 85 standard cars. Occupancy is counted
from entry scans still inside, so ``is_full`` is earned by vehicles
actually present and an exit frees the space the moment it lands.
Closing a lot stops new entries; vehicles already inside may always
leave, and capacity may not shrink below the cars already parked.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, validation, zones
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.parking_common import (
    apply_updates,
    clean_name,
    clean_notes,
    create_coded,
    num,
    pct_x10,
)
from ridgeward.store import Store
from ridgeward.vocab_parking import (
    LOT_STATUSES,
    MAX_CAPACITY,
    MAX_GRACE_MINUTES,
    MAX_HOURLY_CENTS,
    MAX_LOST_TICKET_FEE_CENTS,
    MAX_MAX_STAY_MINUTES,
    MAX_OVERSTAY_CENTS_PER_HOUR,
    MIN_MAX_STAY_MINUTES,
)

_LOT_SELECT = (
    "SELECT l.*, z.code AS zone_code, "
    "(SELECT COUNT(*) FROM parking_entries e WHERE e.lot_id = l.id "
    "AND e.status = 'inside') AS occupancy, "
    "(SELECT COUNT(*) FROM parking_entries e WHERE e.lot_id = l.id "
    "AND e.status = 'inside' AND e.space_kind = 'ev') AS ev_inside, "
    "(SELECT COUNT(*) FROM parking_entries e WHERE e.lot_id = l.id "
    "AND e.status = 'inside' AND e.space_kind = 'accessible') "
    "AS accessible_inside, "
    "(SELECT COUNT(*) FROM parking_entries e WHERE e.lot_id = l.id "
    "AND e.status = 'inside' AND e.space_kind = 'standard') "
    "AS standard_inside, "
    "(SELECT COUNT(*) FROM parking_permits p WHERE p.lot_id = l.id "
    "AND p.status = 'active') AS permits_active, "
    "(SELECT COUNT(*) FROM parking_incidents i WHERE i.lot_id = l.id "
    "AND i.status = 'open') AS incidents_open "
    "FROM parking_lots l JOIN zones z ON z.id = l.zone_id "
)
_LOT_FIELDS_TEXT = (
    "id code name zone_code capacity ev_spaces accessible_spaces status "
    "hourly_cents overstay_cents_per_hour lost_ticket_fee_cents "
    "grace_minutes max_stay_minutes occupancy ev_inside accessible_inside "
    "standard_inside permits_active incidents_open notes"
)
_LOT_FIELDS: tuple[str, ...] = tuple(_LOT_FIELDS_TEXT.split())


def _lot_dict(row: sqlite3.Row) -> dict[str, object]:
    lot = records.row_dict(row, _LOT_FIELDS)
    capacity = num(lot, "capacity")
    occupancy = num(lot, "occupancy")
    lot["standard_spaces"] = capacity - num(lot, "ev_spaces") - num(lot, "accessible_spaces")
    lot["free_spaces"] = capacity - occupancy
    lot["ev_free"] = num(lot, "ev_spaces") - num(lot, "ev_inside")
    lot["accessible_free"] = num(lot, "accessible_spaces") - num(lot, "accessible_inside")
    lot["is_full"] = occupancy >= capacity
    lot["occupancy_pct_x10"] = pct_x10(occupancy, capacity)
    return lot


def get_lot(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _LOT_SELECT + "WHERE l.code = ?", code, "parking lot", "lot_not_found"
    )
    return _lot_dict(row)


def _check_space_mix(capacity: int, ev_spaces: int, accessible_spaces: int) -> None:
    if ev_spaces + accessible_spaces > capacity:
        raise ValidationError(
            f"ev_spaces {ev_spaces} plus accessible_spaces {accessible_spaces} "
            f"exceed capacity {capacity}",
            code="spaces_exceed_capacity",
        )


def _check_max_stay(max_stay_minutes: int) -> int:
    clean = validation.require_int(
        max_stay_minutes, "max_stay_minutes", minimum=0, maximum=MAX_MAX_STAY_MINUTES
    )
    if 0 < clean < MIN_MAX_STAY_MINUTES:
        raise ValidationError(
            f"max_stay_minutes must be 0 (no limit) or at least {MIN_MAX_STAY_MINUTES}",
            code="out_of_range",
        )
    return clean


def _rate(value: int, field: str, maximum: int) -> int:
    return validation.require_int(value, field, minimum=0, maximum=maximum)


def create_lot(
    store: Store,
    actor: str,
    *,
    code: str,
    capacity: int,
    name: str,
    zone_code: str,
    ev_spaces: int = 0,
    accessible_spaces: int = 0,
    status: str = "open",
    hourly_cents: int = 0,
    overstay_cents_per_hour: int = 0,
    lost_ticket_fee_cents: int = 0,
    grace_minutes: int = 0,
    max_stay_minutes: int = 0,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "lot code")
    clean_capacity = validation.require_int(capacity, "capacity", minimum=1, maximum=MAX_CAPACITY)
    clean_ev = validation.require_int(ev_spaces, "ev_spaces", minimum=0, maximum=MAX_CAPACITY)
    clean_accessible = validation.require_int(
        accessible_spaces, "accessible_spaces", minimum=0, maximum=MAX_CAPACITY
    )
    _check_space_mix(clean_capacity, clean_ev, clean_accessible)
    values = (
        clean_code,
        clean_name(name),
        clean_capacity,
        clean_ev,
        clean_accessible,
        validation.require_choice(status, "status", LOT_STATUSES),
        _rate(hourly_cents, "hourly_cents", MAX_HOURLY_CENTS),
        _rate(overstay_cents_per_hour, "overstay_cents_per_hour", MAX_OVERSTAY_CENTS_PER_HOUR),
        _rate(lost_ticket_fee_cents, "lost_ticket_fee_cents", MAX_LOST_TICKET_FEE_CENTS),
        validation.require_int(
            grace_minutes, "grace_minutes", minimum=0, maximum=MAX_GRACE_MINUTES
        ),
        _check_max_stay(max_stay_minutes),
        clean_notes(notes),
    )
    with store.write_transaction():
        create_coded(
            store,
            actor,
            table="parking_lots",
            entity="parking_lot",
            label="parking lot",
            duplicate_code="duplicate_lot_code",
            code=clean_code,
            sql=(
                "INSERT INTO parking_lots(code, name, zone_id, capacity, ev_spaces, "
                "accessible_spaces, status, hourly_cents, overstay_cents_per_hour, "
                "lost_ticket_fee_cents, grace_minutes, max_stay_minutes, notes, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            ),
            values=(
                clean_code,
                values[1],
                zones.zone_id(store.conn, zone_code),
                *values[2:],
            ),
        )
    return get_lot(store.conn, clean_code)


def list_lots(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    full_only: bool = False,
    zone_code: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", LOT_STATUSES)
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    lots = records.filtered_rows(
        conn,
        _LOT_SELECT,
        _LOT_FIELDS,
        (("l.status", clean_status), ("l.zone_id", zone_pk)),
        search_pattern=validation.search_pattern(search),
        search_columns=("l.code", "l.name"),
        order_by="l.code",
        mapper=_lot_dict,
    )
    if full_only:
        lots = [lot for lot in lots if lot["is_full"]]
    return lots


def update_lot(
    store: Store,
    actor: str,
    code: str,
    *,
    status: str | None = None,
    name: str | None = None,
    capacity: int | None = None,
    ev_spaces: int | None = None,
    accessible_spaces: int | None = None,
    hourly_cents: int | None = None,
    overstay_cents_per_hour: int | None = None,
    lost_ticket_fee_cents: int | None = None,
    grace_minutes: int | None = None,
    max_stay_minutes: int | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Correct a lot, resize it, reprice it, or move its status.

    The merged space mix must still fit the merged capacity, and no
    count may shrink below the vehicles of that kind already inside:
    repainting a bay does not move the car parked in it.
    """
    updates: dict[str, object] = {}
    if name is not None:
        updates["name"] = clean_name(name)
    if capacity is not None:
        updates["capacity"] = validation.require_int(
            capacity, "capacity", minimum=1, maximum=MAX_CAPACITY
        )
    if ev_spaces is not None:
        updates["ev_spaces"] = validation.require_int(
            ev_spaces, "ev_spaces", minimum=0, maximum=MAX_CAPACITY
        )
    if accessible_spaces is not None:
        updates["accessible_spaces"] = validation.require_int(
            accessible_spaces, "accessible_spaces", minimum=0, maximum=MAX_CAPACITY
        )
    if status is not None:
        updates["status"] = validation.require_choice(status, "status", LOT_STATUSES)
    if hourly_cents is not None:
        updates["hourly_cents"] = _rate(hourly_cents, "hourly_cents", MAX_HOURLY_CENTS)
    if overstay_cents_per_hour is not None:
        updates["overstay_cents_per_hour"] = _rate(
            overstay_cents_per_hour, "overstay_cents_per_hour", MAX_OVERSTAY_CENTS_PER_HOUR
        )
    if lost_ticket_fee_cents is not None:
        updates["lost_ticket_fee_cents"] = _rate(
            lost_ticket_fee_cents, "lost_ticket_fee_cents", MAX_LOST_TICKET_FEE_CENTS
        )
    if grace_minutes is not None:
        updates["grace_minutes"] = validation.require_int(
            grace_minutes, "grace_minutes", minimum=0, maximum=MAX_GRACE_MINUTES
        )
    if max_stay_minutes is not None:
        updates["max_stay_minutes"] = _check_max_stay(max_stay_minutes)
    if notes is not None:
        updates["notes"] = clean_notes(notes)
    with store.write_transaction():
        lot = get_lot(store.conn, code)
        merged = {**lot, **updates}
        floors = (
            ("capacity", "occupancy"),
            ("ev_spaces", "ev_inside"),
            ("accessible_spaces", "accessible_inside"),
        )
        for field, inside_field in floors:
            if num(merged, field) < num(lot, inside_field):
                raise ConflictError(
                    f"lot {lot['code']} {field} {merged[field]} below "
                    f"{lot[inside_field]} already inside",
                    code="capacity_below_occupancy",
                )
        _check_space_mix(
            num(merged, "capacity"), num(merged, "ev_spaces"), num(merged, "accessible_spaces")
        )
        standard_spaces = (
            num(merged, "capacity") - num(merged, "ev_spaces") - num(merged, "accessible_spaces")
        )
        if standard_spaces < num(lot, "standard_inside"):
            raise ConflictError(
                f"lot {lot['code']} standard spaces {standard_spaces} below "
                f"{lot['standard_inside']} already inside",
                code="capacity_below_occupancy",
            )
        apply_updates(
            store,
            actor,
            table="parking_lots",
            entity="parking_lot",
            record=lot,
            updates=updates,
        )
    return get_lot(store.conn, code)
