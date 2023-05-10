"""Fleet work orders: faults, parts, labour, earned closure.

A work order opens against one vehicle with a fault and a
priority. Parts lines settle quantity times exact unit cents;
labour lines settle exact minutes at an exact hourly rate,
rounded half up to the cent, so the order total is always the
sum of its lines. Closure is earned: the parts side and the
labour side must each be accounted for, either by recorded lines
or by an explicit none declaration at close, and a resolution
must say what was done. A critical-priority open order holds its
vehicle out of the availability report until it closes.
"""

from __future__ import annotations

import sqlite3

from ridgeward import fleet_common as fc
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

records = fc.records
timeutil = fc.timeutil
validation = fc.validation
vocab_fleet = fc.vocab_fleet

_SELECT = (
    "SELECT w.*, v.code AS vehicle_code, "
    "(SELECT COUNT(*) FROM fleet_work_parts p WHERE p.work_id = w.id) AS part_lines, "
    "(SELECT COALESCE(SUM(total_cents), 0) FROM fleet_work_parts p "
    "WHERE p.work_id = w.id) AS parts_cents, "
    "(SELECT COUNT(*) FROM fleet_work_labour l WHERE l.work_id = w.id) AS labour_lines, "
    "(SELECT COALESCE(SUM(minutes), 0) FROM fleet_work_labour l "
    "WHERE l.work_id = w.id) AS labour_minutes, "
    "(SELECT COALESCE(SUM(total_cents), 0) FROM fleet_work_labour l "
    "WHERE l.work_id = w.id) AS labour_cents "
    "FROM fleet_work_orders w JOIN vehicles v ON v.id = w.vehicle_id "
)
_FIELDS = (
    "id",
    "code",
    "vehicle_code",
    "fault",
    "priority",
    "status",
    "opened_on",
    "closed_on",
    "resolution",
    "none_parts",
    "none_labour",
    "notes",
    "part_lines",
    "parts_cents",
    "labour_lines",
    "labour_minutes",
    "labour_cents",
)


def _view(row: sqlite3.Row) -> dict[str, object]:
    entry = records.row_dict(row, _FIELDS)
    entry["none_parts"] = bool(entry["none_parts"])
    entry["none_labour"] = bool(entry["none_labour"])
    entry["total_cents"] = int(row["parts_cents"]) + int(row["labour_cents"])
    return entry


def _work_view(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _SELECT + "WHERE w.code = ?", code, "work order", "work_order_not_found"
    )
    return _view(row)


def create_work_order(
    store: Store,
    actor: str,
    *,
    code: str,
    vehicle_code: str,
    fault: str,
    priority: str = "normal",
    opened_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "work order code")
    clean_fault = validation.require_text(fault, "fault", max_length=300)
    clean_priority = validation.require_choice(priority, "priority", vocab_fleet.WORK_PRIORITIES)
    day = fc.clean_day(opened_on, "opened_on")
    clean_notes = validation.optional_text(notes, "notes")
    with store.write_transaction():
        vehicle = fc.workshop_vehicle(store.conn, vehicle_code, "new work orders")
        records.ensure_code_available(
            store.conn,
            "fleet_work_orders",
            clean_code,
            label="work order",
            error_code="duplicate_work_order_code",
        )
        stamp = timeutil.now_stamp()
        store.insert_audited(
            actor,
            "create",
            "fleet_work_order",
            "INSERT INTO fleet_work_orders(code, vehicle_id, fault, priority, status, "
            "opened_on, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'open', ?, ?, ?, ?)",
            (
                clean_code,
                vehicle["id"],
                clean_fault,
                clean_priority,
                timeutil.format_date(day),
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "vehicle": vehicle["code"], "priority": clean_priority},
        )
    return _work_view(store.conn, clean_code)


def list_work_orders(
    conn: sqlite3.Connection,
    *,
    vehicle_code: str | None = None,
    status: str | None = None,
    priority: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab_fleet.WORK_STATUSES)
    clean_priority = validation.optional_choice(priority, "priority", vocab_fleet.WORK_PRIORITIES)
    vehicle_pk = None
    if vehicle_code:
        from ridgeward import fleet

        vehicle_pk = fc.num(fleet.get_vehicle(conn, vehicle_code), "id")
    rows = conn.execute(
        _SELECT + "WHERE (? IS NULL OR w.vehicle_id = ?) AND (? IS NULL OR w.status = ?) "
        "AND (? IS NULL OR w.priority = ?) "
        "ORDER BY CASE w.priority WHEN 'critical' THEN 0 WHEN 'high' THEN 1 "
        "WHEN 'normal' THEN 2 ELSE 3 END, w.opened_on, w.code",
        (vehicle_pk, vehicle_pk, clean_status, clean_status, clean_priority, clean_priority),
    ).fetchall()
    return [_view(row) for row in rows]


def show_work_order(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    """One order with its part and labour lines spelled out."""
    entry = _work_view(conn, code)
    parts = conn.execute(
        "SELECT id, name, quantity, unit_cents, total_cents FROM fleet_work_parts "
        "WHERE work_id = ? ORDER BY id",
        (entry["id"],),
    ).fetchall()
    entry["parts"] = [
        records.row_dict(row, ("id", "name", "quantity", "unit_cents", "total_cents"))
        for row in parts
    ]
    labour = conn.execute(
        "SELECT l.id, m.code AS member_code, l.mechanic, l.minutes, "
        "l.rate_cents_per_hour, l.total_cents, l.worked_on FROM fleet_work_labour l "
        "LEFT JOIN members m ON m.id = l.member_id WHERE l.work_id = ? ORDER BY l.id",
        (entry["id"],),
    ).fetchall()
    entry["labour"] = [
        records.row_dict(
            row,
            (
                "id",
                "member_code",
                "mechanic",
                "minutes",
                "rate_cents_per_hour",
                "total_cents",
                "worked_on",
            ),
        )
        for row in labour
    ]
    return entry


def _line_entry(store: Store, code: str, line_id: int, total: int) -> dict[str, object]:
    entry = _work_view(store.conn, code)
    entry["line_id"] = line_id
    entry["line_total_cents"] = total
    return entry


def _open_order(store: Store, code: str, action: str) -> dict[str, object]:
    entry = _work_view(store.conn, code)
    if entry["status"] != "open":
        raise ConflictError(
            f"work order {code} is {entry['status']}; no {action}",
            code="work_order_not_open",
        )
    return entry


def add_part(
    store: Store,
    actor: str,
    code: str,
    *,
    name: str,
    quantity: int,
    unit_cents: int,
) -> dict[str, object]:
    """One parts line: quantity times exact unit cents, no rounding."""
    clean_name = validation.require_text(name, "name", max_length=160)
    clean_quantity = validation.require_int(
        quantity, "quantity", minimum=1, maximum=vocab_fleet.MAX_PART_QUANTITY
    )
    clean_unit = validation.require_int(
        unit_cents, "unit_cents", minimum=0, maximum=vocab_fleet.MAX_UNIT_CENTS
    )
    total = clean_quantity * clean_unit
    with store.write_transaction():
        order = _open_order(store, code, "new part lines")
        line_id = store.insert_audited(
            actor,
            "work_part",
            "fleet_work_order",
            "INSERT INTO fleet_work_parts(work_id, name, quantity, unit_cents, "
            "total_cents, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (order["id"], clean_name, clean_quantity, clean_unit, total, timeutil.now_stamp()),
            lambda line_id: {
                "code": code,
                "line_id": line_id,
                "name": clean_name,
                "total_cents": total,
            },
            entity_id=fc.num(order, "id"),
        )
    return _line_entry(store, code, line_id, total)


def add_labour(
    store: Store,
    actor: str,
    code: str,
    *,
    minutes: int,
    rate_cents_per_hour: int,
    member_code: str | None = None,
    mechanic: str = "",
    worked_on: str | None = None,
) -> dict[str, object]:
    """One labour line: exact minutes at an exact hourly rate.

    The line total is minutes times rate over sixty, rounded half
    up to the cent; the order total stays the sum of its lines.
    The mechanic is a member, a named outside mechanic, or both
    recorded side by side -- but never neither.
    """
    clean_minutes = validation.require_int(
        minutes, "minutes", minimum=1, maximum=vocab_fleet.MAX_LABOUR_MINUTES
    )
    clean_rate = validation.require_int(
        rate_cents_per_hour,
        "rate_cents_per_hour",
        minimum=0,
        maximum=vocab_fleet.MAX_RATE_CENTS_PER_HOUR,
    )
    clean_mechanic = validation.optional_text(mechanic, "mechanic", max_length=120)
    if not member_code and not clean_mechanic:
        raise ValidationError(
            "labour needs --member, --mechanic, or both", code="mechanic_required"
        )
    day = fc.clean_day(worked_on, "worked_on")
    total = fc.ratio_round(clean_minutes * clean_rate, 60)
    with store.write_transaction():
        order = _open_order(store, code, "new labour lines")
        if day < timeutil.parse_stored_date(str(order["opened_on"])):
            raise ValidationError(
                f"worked_on {timeutil.format_date(day)} precedes opened_on {order['opened_on']}",
                code="labour_before_open",
            )
        member_pk = None
        if member_code:
            from ridgeward import members

            member_pk = members.active_member_id(store.conn, member_code, "mechanic")
        line_id = store.insert_audited(
            actor,
            "work_labour",
            "fleet_work_order",
            "INSERT INTO fleet_work_labour(work_id, member_id, mechanic, minutes, "
            "rate_cents_per_hour, total_cents, worked_on, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                order["id"],
                member_pk,
                clean_mechanic,
                clean_minutes,
                clean_rate,
                total,
                timeutil.format_date(day),
                timeutil.now_stamp(),
            ),
            lambda line_id: {
                "code": code,
                "line_id": line_id,
                "minutes": clean_minutes,
                "total_cents": total,
            },
            entity_id=fc.num(order, "id"),
        )
    return _line_entry(store, code, line_id, total)


def close_work_order(
    store: Store,
    actor: str,
    code: str,
    *,
    resolution: str,
    none_parts: bool = False,
    none_labour: bool = False,
    closed_on: str | None = None,
) -> dict[str, object]:
    """Close only when both sides of the account are explained.

    Each side is accounted for by recorded lines or by the
    explicit none declaration for that side; declaring none over
    recorded lines is a contradiction and refused, so the stored
    flags always agree with the lines they describe.
    """
    clean_resolution = validation.require_text(resolution, "resolution", max_length=300)
    day = fc.clean_day(closed_on, "closed_on")
    with store.write_transaction():
        order = _open_order(store, code, "closure")
        if day < timeutil.parse_stored_date(str(order["opened_on"])):
            raise ValidationError(
                f"closed_on {timeutil.format_date(day)} precedes opened_on {order['opened_on']}",
                code="close_before_open",
            )
        for side, lines, declared in (
            ("parts", fc.num(order, "part_lines"), none_parts),
            ("labour", fc.num(order, "labour_lines"), none_labour),
        ):
            if lines and declared:
                raise ConflictError(
                    f"work order {code} has {side} lines; --none-{side} contradicts them",
                    code=f"none_{side}_contradiction",
                )
            if not lines and not declared:
                raise ConflictError(
                    f"work order {code} has no {side} lines; record them or declare --none-{side}",
                    code=f"{side}_unaccounted",
                )
        store.execute_audited(
            actor,
            "work_close",
            "fleet_work_order",
            fc.num(order, "id"),
            "UPDATE fleet_work_orders SET status = 'closed', closed_on = ?, "
            "resolution = ?, none_parts = ?, none_labour = ?, updated_at = ? WHERE id = ?",
            (
                timeutil.format_date(day),
                clean_resolution,
                int(none_parts),
                int(none_labour),
                timeutil.now_stamp(),
                order["id"],
            ),
            {
                "code": code,
                "total_cents": order["total_cents"],
                "none_parts": none_parts,
                "none_labour": none_labour,
            },
        )
    return _work_view(store.conn, code)
