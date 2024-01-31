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

from ridgeward import records, school_common, timeutil, validation, vocab_school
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
_ITEM_FIELDS_TEXT = (
    "id code kind size status daily_rate_cents rentals_total rentals_returned "
    "revenue_cents damage_cents_total current_rental_code notes"
)
_ITEM_FIELDS: tuple[str, ...] = tuple(_ITEM_FIELDS_TEXT.split())
_RENTAL_SELECT = (
    "SELECT r.*, i.code AS item_code, i.kind AS item_kind, "
    "i.size AS item_size, b.code AS booking_code, "
    "(SELECT COUNT(*) FROM rental_damage d WHERE d.rental_id = r.id) "
    "AS damage_reports "
    "FROM rentals r JOIN rental_items i ON i.id = r.item_id "
    "LEFT JOIN lesson_bookings b ON b.id = r.booking_id "
)
_RENTAL_FIELDS_TEXT = (
    "id code item_code item_kind item_size booking_code customer_name status "
    "out_at due_at in_at daily_rate_cents periods charge_cents damage_cents "
    "damage_reports total_cents notes"
)
_RENTAL_FIELDS: tuple[str, ...] = tuple(_RENTAL_FIELDS_TEXT.split())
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
    conn: records.Connection,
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


set_item_status = records.status_setter(
    get_item,
    vocab_school.ITEM_STATUSES,
    "rental_items",
    "rental_item",
    "rental item",
    transitions=vocab_school.ITEM_TRANSITIONS,
)


def list_damage(conn: records.Connection, rental_id: object) -> list[dict[str, object]]:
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
