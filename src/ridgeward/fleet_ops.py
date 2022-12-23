"""Fleet operations: wear, operator licences, assignments.

Wear measurements record remaining tyre tread or track depth in
exact tenths of a millimetre against the component limit; the
state is derived -- critical at or below the limit, worn inside
the ordering margin above it, ok beyond that -- and only the
latest measurement per component and position speaks for the
machine. Operator licences bind one member to one vehicle kind
inside a validity window. Assignments put a licensed operator on
an in-service vehicle for a timed window and refuse any overlap
for the operator or the vehicle, so nobody and no machine is
ever in two places at once.
"""

from __future__ import annotations

import sqlite3

from ridgeward import fleet, fleet_common as fc
from ridgeward import members, records, timeutil, validation, vocab_fleet
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_WEAR_SELECT = (
    "SELECT w.*, v.code AS vehicle_code FROM fleet_wear_measurements w "
    "JOIN vehicles v ON v.id = w.vehicle_id "
)
_WEAR_FIELDS = tuple(
    "id vehicle_code component position measured_on remaining_tenths_mm "
    "limit_tenths_mm odometer_km engine_hours notes".split()
)


def _wear_state(remaining: int, limit: int) -> str:
    if remaining <= limit:
        return "critical"
    if remaining <= limit + vocab_fleet.WEAR_WORN_MARGIN_TENTHS_MM:
        return "worn"
    return "ok"


def _wear_view(row: sqlite3.Row) -> dict[str, object]:
    entry = records.row_dict(row, _WEAR_FIELDS)
    entry["margin_tenths_mm"] = int(row["remaining_tenths_mm"]) - int(row["limit_tenths_mm"])
    entry["state"] = _wear_state(int(row["remaining_tenths_mm"]), int(row["limit_tenths_mm"]))
    return entry


def record_wear(
    store: Store,
    actor: str,
    *,
    vehicle_code: str,
    component: str,
    position: str,
    remaining_tenths_mm: int,
    limit_tenths_mm: int,
    measured_on: str | None = None,
    odometer_km: int | None = None,
    engine_hours: int | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_component = validation.require_choice(
        component, "component", vocab_fleet.WEAR_COMPONENTS
    )
    clean_position = validation.require_choice(position, "position", vocab_fleet.WEAR_POSITIONS)
    clean_remaining = validation.require_int(
        remaining_tenths_mm,
        "remaining_tenths_mm",
        minimum=0,
        maximum=vocab_fleet.MAX_WEAR_TENTHS_MM,
    )
    clean_limit = validation.require_int(
        limit_tenths_mm, "limit_tenths_mm", minimum=0, maximum=vocab_fleet.MAX_WEAR_TENTHS_MM
    )
    day = fc.clean_day(measured_on, "measured_on")
    clean_notes = validation.optional_text(notes, "notes")
    with store.write_transaction():
        vehicle = fc.workshop_vehicle(store.conn, vehicle_code, "new wear measurements")
        clean_km, clean_hours = fc.check_readings(vehicle, odometer_km, engine_hours)
        line_id = records.insert(
            store.conn,
            "INSERT INTO fleet_wear_measurements(vehicle_id, component, position, "
            "measured_on, remaining_tenths_mm, limit_tenths_mm, odometer_km, "
            "engine_hours, notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                vehicle["id"],
                clean_component,
                clean_position,
                timeutil.format_date(day),
                clean_remaining,
                clean_limit,
                clean_km,
                clean_hours,
                clean_notes,
                timeutil.now_stamp(),
            ),
        )
        fc.advance_readings(store, fc.num(vehicle, "id"), clean_km, clean_hours)
        store.audit(
            actor,
            "wear_measurement",
            "vehicle",
            fc.num(vehicle, "id"),
            {
                "code": vehicle["code"],
                "line_id": line_id,
                "component": clean_component,
                "position": clean_position,
                "state": _wear_state(clean_remaining, clean_limit),
            },
        )
    row = store.conn.execute(_WEAR_SELECT + "WHERE w.id = ?", (line_id,)).fetchone()
    return _wear_view(row)


def list_wear(
    conn: sqlite3.Connection,
    *,
    vehicle_code: str | None = None,
    component: str | None = None,
    latest_only: bool = False,
    state: str | None = None,
) -> list[dict[str, object]]:
    clean_component = validation.optional_choice(
        component, "component", vocab_fleet.WEAR_COMPONENTS
    )
    clean_state = validation.optional_choice(state, "state", ("ok", "worn", "critical"))
    vehicle_pk = fc.num(fleet.get_vehicle(conn, vehicle_code), "id") if vehicle_code else None
    rows = conn.execute(
        _WEAR_SELECT
        + "WHERE (? IS NULL OR w.vehicle_id = ?) AND (? IS NULL OR w.component = ?) "
        "ORDER BY v.code, w.component, w.position, w.measured_on, w.id",
        (vehicle_pk, vehicle_pk, clean_component, clean_component),
    ).fetchall()
    views = [_wear_view(row) for row in rows]
    if latest_only:
        newest: dict[tuple[object, object, object], dict[str, object]] = {}
        for view in views:
            key = (view["vehicle_code"], view["component"], view["position"])
            newest[key] = view
        views = [newest[key] for key in sorted(newest, key=lambda k: tuple(str(x) for x in k))]
    if clean_state is not None:
        views = [view for view in views if view["state"] == clean_state]
    return views


_LICENCE_SELECT = (
    "SELECT l.*, m.code AS member_code FROM fleet_licences l "
    "JOIN members m ON m.id = l.member_id "
)
_LICENCE_FIELDS = tuple(
    "id code member_code vehicle_kind licence_number issued_on "
    "expires_on status notes".split()
)


def create_licence(
    store: Store,
    actor: str,
    *,
    code: str,
    member_code: str,
    vehicle_kind: str,
    licence_number: str,
    issued_on: str,
    expires_on: str,
    notes: str = "",
) -> dict[str, object]:
    from ridgeward import vocab

    clean_code = validation.require_code(code, "licence code")
    clean_kind = validation.require_choice(vehicle_kind, "vehicle_kind", vocab.VEHICLE_KINDS)
    clean_number = validation.require_text(licence_number, "licence_number", max_length=60)
    issued = timeutil.parse_date(issued_on, "issued_on")
    expires = timeutil.parse_date(expires_on, "expires_on")
    if expires <= issued:
        raise ValidationError(
            f"expires_on {expires_on} must follow issued_on {issued_on}",
            code="licence_window_backwards",
        )
    clean_notes = validation.optional_text(notes, "notes")
    with store.write_transaction():
        member_pk = members.active_member_id(store.conn, member_code, "operator")
        duplicate = store.conn.execute(
            "SELECT code FROM fleet_licences WHERE member_id = ? AND vehicle_kind = ? "
            "AND status = 'active' AND expires_on >= ? AND issued_on <= ?",
            (
                member_pk,
                clean_kind,
                timeutil.format_date(issued),
                timeutil.format_date(expires),
            ),
        ).fetchone()
        if duplicate is not None:
            raise ConflictError(
                f"member {member_code} already holds active {clean_kind} "
                f"licence {duplicate['code']} over that window",
                code="duplicate_licence",
            )
        records.ensure_code_available(
            store.conn,
            "fleet_licences",
            clean_code,
            label="licence",
            error_code="duplicate_licence_code",
        )
        stamp = timeutil.now_stamp()
        store.insert_audited(
            actor,
            "create",
            "fleet_licence",
            "INSERT INTO fleet_licences(code, member_id, vehicle_kind, licence_number, "
            "issued_on, expires_on, status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)",
            (
                clean_code,
                member_pk,
                clean_kind,
                clean_number,
                timeutil.format_date(issued),
                timeutil.format_date(expires),
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "member": member_code, "vehicle_kind": clean_kind},
        )
    row = records.fetch_by_code(
        store.conn, _LICENCE_SELECT + "WHERE l.code = ?", clean_code, "licence", "licence_not_found"
    )
    return records.row_dict(row, _LICENCE_FIELDS)


def list_licences(
    conn: sqlite3.Connection,
    *,
    member_code: str | None = None,
    vehicle_kind: str | None = None,
    status: str | None = None,
) -> list[dict[str, object]]:
    from ridgeward import vocab

    clean_kind = validation.optional_choice(vehicle_kind, "vehicle_kind", vocab.VEHICLE_KINDS)
    clean_status = validation.optional_choice(status, "status", vocab_fleet.LICENCE_STATUSES)
    member_pk = members.member_id(conn, member_code) if member_code else None
    rows = conn.execute(
        _LICENCE_SELECT
        + "WHERE (? IS NULL OR l.member_id = ?) AND (? IS NULL OR l.vehicle_kind = ?) "
        "AND (? IS NULL OR l.status = ?) ORDER BY m.code, l.vehicle_kind, l.code",
        (member_pk, member_pk, clean_kind, clean_kind, clean_status, clean_status),
    ).fetchall()
    return [records.row_dict(row, _LICENCE_FIELDS) for row in rows]


def _licensed_operator(
    conn: sqlite3.Connection, member_code: str, vehicle_kind: str, on_day: object
) -> dict[str, object]:
    """An active member holding a licence for the kind on that day."""
    member = members.active_member(conn, member_code, "operator")
    row = conn.execute(
        "SELECT code FROM fleet_licences WHERE member_id = ? AND vehicle_kind = ? "
        "AND status = 'active' AND issued_on <= ? AND expires_on >= ?",
        (member["id"], vehicle_kind, on_day, on_day),
    ).fetchone()
    if row is None:
        raise ConflictError(
            f"operator {member_code} holds no active {vehicle_kind} licence on {on_day}",
            code="operator_not_licensed",
        )
    return member
