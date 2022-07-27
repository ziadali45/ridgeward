"""Rental fleet, rentals, and damage reports.

An item (skis, boots, poles, helmet, snowboard, each with a size and
a daily rate in whole cents) is ``rented`` only while a rental is
out; manual status moves cover maintenance and retirement. A rental
is booking-linked or walk-in, snapshots the item's daily rate, and
on return charges that rate per started 24-hour period, plus any
damage charges reported against it. Damage may be reported while
the item is out or after it comes back; a returned rental's total
moves with each report, in the same transaction.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import records, school_bookings, school_common, timeutil, validation, vocab_school
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_ITEM_SELECT = (
    "SELECT i.*, "
    "(SELECT COUNT(*) FROM rentals r WHERE r.item_id = i.id) AS rentals_total, "
    "(SELECT COUNT(*) FROM rentals r WHERE r.item_id = i.id "
    "AND r.status = 'returned') AS rentals_returned, "
    "(SELECT COALESCE(SUM(r.total_cents), 0) FROM rentals r "
    "WHERE r.item_id = i.id AND r.status = 'returned') AS revenue_cents, "
    "(SELECT COALESCE(SUM(r.damage_cents), 0) FROM rentals r "
    "WHERE r.item_id = i.id) AS damage_cents_total, "
    "(SELECT r.code FROM rentals r WHERE r.item_id = i.id "
    "AND r.status = 'out' ORDER BY r.id LIMIT 1) AS current_rental_code "
    "FROM rental_items i "
)
_ITEM_FIELDS = (
    "id",
    "code",
    "kind",
    "size",
    "status",
    "daily_rate_cents",
    "rentals_total",
    "rentals_returned",
    "revenue_cents",
    "damage_cents_total",
    "current_rental_code",
    "notes",
)
_RENTAL_SELECT = (
    "SELECT r.*, i.code AS item_code, i.kind AS item_kind, "
    "i.size AS item_size, b.code AS booking_code, "
    "(SELECT COUNT(*) FROM rental_damage d WHERE d.rental_id = r.id) "
    "AS damage_reports "
    "FROM rentals r JOIN rental_items i ON i.id = r.item_id "
    "LEFT JOIN lesson_bookings b ON b.id = r.booking_id "
)
_RENTAL_FIELDS = (
    "id",
    "code",
    "item_code",
    "item_kind",
    "item_size",
    "booking_code",
    "customer_name",
    "status",
    "out_at",
    "due_at",
    "in_at",
    "daily_rate_cents",
    "periods",
    "charge_cents",
    "damage_cents",
    "damage_reports",
    "total_cents",
    "notes",
)
_DAMAGE_FIELDS = ("id", "description", "charge_cents", "reported_at")

get_item = records.code_getter(
    _ITEM_SELECT + "WHERE i.code = ?", _ITEM_FIELDS, "rental item", "item_not_found"
)
get_rental = records.code_getter(
    _RENTAL_SELECT + "WHERE r.code = ?", _RENTAL_FIELDS, "rental", "rental_not_found"
)


def create_item(
    store: Store,
    actor: str,
    *,
    code: str,
    kind: str,
    size: str,
    daily_rate_cents: int,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "item code")
    clean_kind = validation.require_choice(kind, "kind", vocab_school.ITEM_KINDS)
    clean_size = validation.require_text(size, "size", max_length=40)
    rate = school_common.require_cents(
        daily_rate_cents, "daily_rate_cents", vocab_school.MAX_DAILY_RATE_CENTS, minimum=1
    )
    with store.write_transaction():
        records.ensure_code_available(
            store.conn, "rental_items", clean_code, "rental item", "duplicate_item_code"
        )
        store.insert_register(
            actor,
            "rental_item",
            "INSERT INTO rental_items(code, kind, size, status, "
            "daily_rate_cents, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, 'available', ?, ?, ?, ?)",
            (
                clean_code,
                clean_kind,
                clean_size,
                rate,
                validation.optional_text(notes, "notes"),
            ),
            clean_code,
        )
    return get_item(store.conn, clean_code)


def list_items(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    kind: str | None = None,
    size: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab_school.ITEM_STATUSES)
    clean_kind = validation.optional_choice(kind, "kind", vocab_school.ITEM_KINDS)
    clean_size = validation.optional_text(size, "size", max_length=40) or None
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _ITEM_SELECT + "WHERE (? IS NULL OR i.status = ?) AND (? IS NULL OR i.kind = ?) "
        "AND (? IS NULL OR i.size = ?) "
        "AND (? IS NULL OR i.code LIKE ? ESCAPE '\\' OR i.size LIKE ? ESCAPE '\\') "
        "ORDER BY i.kind, i.code",
        (clean_status,) * 2 + (clean_kind,) * 2 + (clean_size,) * 2 + (pattern,) * 3,
    ).fetchall()
    return [records.row_dict(row, _ITEM_FIELDS) for row in rows]


def set_item_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab_school.ITEM_STATUSES)
    with store.write_transaction():
        item = get_item(store.conn, code)
        records.require_transition(
            vocab_school.ITEM_TRANSITIONS,
            str(item["status"]),
            clean_status,
            "rental item",
            str(item["code"]),
        )
        store.conn.execute(
            "UPDATE rental_items SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), item["id"]),
        )
        store.audit(
            actor,
            "status",
            "rental_item",
            records.record_id(item),
            {"code": item["code"], "from": item["status"], "to": clean_status},
        )
    return get_item(store.conn, code)


def rent_out(
    store: Store,
    actor: str,
    *,
    code: str,
    item_code: str,
    customer_name: str | None = None,
    booking_code: str | None = None,
    out_at: str | None = None,
    due_at: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    """Send an available item out, walk-in or against a live booking."""
    clean_code = validation.require_code(code, "rental code")
    out = school_common.moment(out_at, "out_at")
    due = (
        timeutil.parse_datetime(due_at, "due_at")
        if due_at
        else out + timedelta(hours=vocab_school.RENTAL_PERIOD_HOURS)
    )
    if due <= out:
        raise ValidationError("due_at must be after out_at", code="invalid_interval")
    if due - out > timedelta(days=vocab_school.MAX_RENTAL_DAYS):
        raise ValidationError(
            f"a rental may run at most {vocab_school.MAX_RENTAL_DAYS} days",
            code="interval_too_long",
        )
    customer = validation.optional_text(customer_name, "customer_name", max_length=160)
    if not customer and not booking_code:
        raise ValidationError(
            "a walk-in rental needs --customer-name (or link a --booking)",
            code="missing_field",
        )
    with store.write_transaction():
        item = get_item(store.conn, item_code)
        if item["status"] != "available":
            raise ConflictError(
                f"rental item {item['code']} is {item['status']} and cannot go out",
                code="item_not_available",
            )
        booking_id: object = None
        if booking_code:
            booking = school_bookings.get_booking(store.conn, booking_code)
            if booking["status"] == "cancelled":
                raise ConflictError(
                    f"lesson booking {booking['code']} is cancelled; "
                    "rentals link to live or taught bookings",
                    code="booking_cancelled",
                )
            booking_id = booking["id"]
            customer = customer or f"booking {booking['code']}"
        records.ensure_code_available(
            store.conn, "rentals", clean_code, "rental", "duplicate_rental_code"
        )
        store.insert_register(
            actor,
            "rental",
            "INSERT INTO rentals(code, item_id, booking_id, customer_name, "
            "status, out_at, due_at, daily_rate_cents, notes, "
            "created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'out', ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                item["id"],
                booking_id,
                customer,
                timeutil.format_datetime(out),
                timeutil.format_datetime(due),
                item["daily_rate_cents"],
                validation.optional_text(notes, "notes"),
            ),
            clean_code,
        )
        store.conn.execute(
            "UPDATE rental_items SET status = 'rented', updated_at = ? WHERE id = ?",
            (timeutil.now_stamp(), item["id"]),
        )
    return get_rental(store.conn, clean_code)


def rent_in(store: Store, actor: str, code: str, *, in_at: str | None = None) -> dict[str, object]:
    """Take an item back and settle its exact charge."""
    returned = school_common.moment(in_at, "in_at")
    with store.write_transaction():
        rental = get_rental(store.conn, code)
        if rental["status"] != "out":
            raise ConflictError(
                f"rental {rental['code']} is already {rental['status']}",
                code="rental_not_out",
            )
        out = timeutil.parse_stored_datetime(str(rental["out_at"]))
        if returned <= out:
            raise ValidationError("in_at must be after out_at", code="invalid_interval")
        periods = school_common.rental_periods(out, returned)
        charge = periods * int(str(rental["daily_rate_cents"]))
        damage = int(str(rental["damage_cents"]))
        store.conn.execute(
            "UPDATE rentals SET status = 'returned', in_at = ?, periods = ?, "
            "charge_cents = ?, total_cents = ?, updated_at = ? WHERE id = ?",
            (
                timeutil.format_datetime(returned),
                periods,
                charge,
                charge + damage,
                timeutil.now_stamp(),
                rental["id"],
            ),
        )
        store.conn.execute(
            "UPDATE rental_items SET status = 'available', updated_at = ? WHERE code = ?",
            (timeutil.now_stamp(), rental["item_code"]),
        )
        store.audit(
            actor,
            "return",
            "rental",
            records.record_id(rental),
            {
                "code": rental["code"],
                "periods": periods,
                "charge_cents": charge,
                "damage_cents": damage,
                "total_cents": charge + damage,
            },
        )
    result = get_rental(store.conn, code)
    due = timeutil.parse_stored_datetime(str(result["due_at"]))
    result["overdue_minutes"] = max(0, int((returned - due).total_seconds()) // 60)
    return result


def list_rentals(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    item_code: str | None = None,
    booking_code: str | None = None,
    overdue_only: bool = False,
    as_of: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab_school.RENTAL_STATUSES)
    item_id = records.record_id(get_item(conn, item_code)) if item_code else None
    booking_id = (
        records.record_id(school_bookings.get_booking(conn, booking_code)) if booking_code else None
    )
    as_of_text = (
        timeutil.format_datetime(school_common.moment(as_of, "as_of")) if overdue_only else None
    )
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _RENTAL_SELECT + "WHERE (? IS NULL OR r.status = ?) AND (? IS NULL OR r.item_id = ?) "
        "AND (? IS NULL OR r.booking_id = ?) "
        "AND (? IS NULL OR (r.status = 'out' AND r.due_at < ?)) "
        "AND (? IS NULL OR r.code LIKE ? ESCAPE '\\' "
        "OR r.customer_name LIKE ? ESCAPE '\\' OR i.code LIKE ? ESCAPE '\\') "
        "ORDER BY r.out_at, r.code",
        (clean_status,) * 2
        + (item_id,) * 2
        + (booking_id,) * 2
        + (as_of_text,) * 2
        + (pattern,) * 4,
    ).fetchall()
    return [records.row_dict(row, _RENTAL_FIELDS) for row in rows]


def list_damage(conn: sqlite3.Connection, rental_id: object) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT id, description, charge_cents, reported_at FROM rental_damage "
        "WHERE rental_id = ? ORDER BY id",
        (rental_id,),
    ).fetchall()
    return [records.row_dict(row, _DAMAGE_FIELDS) for row in rows]


def record_damage(
    store: Store,
    actor: str,
    *,
    rental_code: str,
    description: str,
    charge_cents: int,
    reported_at: str | None = None,
) -> dict[str, object]:
    """Charge damage against a rental, out or already returned."""
    clean_description = validation.require_text(description, "description", max_length=300)
    charge = school_common.require_cents(
        charge_cents, "charge_cents", vocab_school.MAX_DAMAGE_CENTS, minimum=1
    )
    reported = school_common.moment(reported_at, "reported_at")
    with store.write_transaction():
        rental = get_rental(store.conn, rental_code)
        stamp = timeutil.now_stamp()
        damage_id = store.insert_audited(
            actor,
            "damage",
            "rental_damage",
            "INSERT INTO rental_damage(rental_id, description, charge_cents, "
            "reported_at, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                rental["id"],
                clean_description,
                charge,
                timeutil.format_datetime(reported),
                stamp,
                stamp,
            ),
            {"rental": rental["code"], "charge_cents": charge},
        )
        store.conn.execute(
            "UPDATE rentals SET damage_cents = damage_cents + ?, "
            "total_cents = CASE WHEN status = 'returned' "
            "THEN charge_cents + damage_cents + ? ELSE total_cents END, "
            "updated_at = ? WHERE id = ?",
            (charge, charge, stamp, rental["id"]),
        )
        row = store.conn.execute(
            "SELECT id, description, charge_cents, reported_at FROM rental_damage WHERE id = ?",
            (damage_id,),
        ).fetchone()
        damage = records.row_dict(row, _DAMAGE_FIELDS)
    damage["rental_code"] = rental["code"]
    updated = get_rental(store.conn, rental_code)
    damage["rental_damage_cents"] = updated["damage_cents"]
    damage["rental_total_cents"] = updated["total_cents"]
    return damage
