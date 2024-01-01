"""School rental moves: out, in, and the rental list.

school_rentals holds the item register and damage; this
module moves items out on rental and back in."""

from __future__ import annotations

from datetime import timedelta

from ridgeward import records, school_bookings, school_common, timeutil, validation, vocab_school
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.school_rentals import _RENTAL_FIELDS, _RENTAL_SELECT, get_item, get_rental
from ridgeward.store import Store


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
        store.execute_audited(
            actor,
            "return",
            "rental",
            records.record_id(rental),
            "UPDATE rental_items SET status = 'available', updated_at = ? WHERE code = ?",
            (timeutil.now_stamp(), rental["item_code"]),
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
    conn: records.Connection,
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
