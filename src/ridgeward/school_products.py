"""Lesson products: what the school sells, at an exact per-student price.

A product fixes the kind (group, private, kids, race), discipline,
duration in whole minutes, the most students one session may hold,
the price per student in whole cents, and the cancellation fee
percent kept inside the free-cancellation window. Retiring a product
stops new bookings; existing bookings keep the price and fee they
were sold at because both are snapshotted onto the booking.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, school_common, timeutil, validation, vocab_school
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_SELECT = (
    "SELECT p.*, "
    "(SELECT COUNT(*) FROM lesson_bookings b WHERE b.product_id = p.id) "
    "AS bookings_total, "
    "(SELECT COUNT(*) FROM lesson_bookings b WHERE b.product_id = p.id "
    "AND b.status IN ('booked', 'confirmed')) AS bookings_live, "
    "(SELECT COALESCE(SUM(b.total_cents), 0) FROM lesson_bookings b "
    "WHERE b.product_id = p.id AND b.status != 'cancelled') "
    "AS gross_cents, "
    "(SELECT COALESCE(SUM(b.cancel_fee_cents), 0) FROM lesson_bookings b "
    "WHERE b.product_id = p.id AND b.status = 'cancelled') "
    "AS cancel_fees_cents "
    "FROM lesson_products p "
)
_FIELDS = (
    "id",
    "code",
    "name",
    "kind",
    "discipline",
    "duration_minutes",
    "max_students",
    "price_cents",
    "cancel_fee_pct",
    "status",
    "bookings_total",
    "bookings_live",
    "gross_cents",
    "cancel_fees_cents",
    "notes",
)

get_product = records.code_getter(
    _SELECT + "WHERE p.code = ?", _FIELDS, "lesson product", "product_not_found"
)


def create_product(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str,
    discipline: str,
    duration_minutes: int,
    max_students: int,
    price_cents: int,
    cancel_fee_pct: int = vocab_school.DEFAULT_CANCEL_FEE_PCT,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "product code")
    clean_name = validation.require_text(name, "name", max_length=160)
    clean_kind = validation.require_choice(kind, "kind", vocab_school.PRODUCT_KINDS)
    clean_discipline = validation.require_choice(discipline, "discipline", vocab_school.DISCIPLINES)
    duration = validation.require_int(
        duration_minutes,
        "duration_minutes",
        minimum=vocab_school.MIN_DURATION_MINUTES,
        maximum=vocab_school.MAX_DURATION_MINUTES,
    )
    capacity = validation.require_int(
        max_students, "max_students", minimum=1, maximum=vocab_school.MAX_STUDENTS
    )
    if clean_kind == "private" and capacity != 1:
        raise ValidationError(
            f"a private lesson holds exactly 1 student, got max_students {capacity}",
            code="private_capacity",
        )
    price = school_common.require_cents(
        price_cents, "price_cents", vocab_school.MAX_PRICE_CENTS, minimum=1
    )
    fee_pct = validation.require_int(cancel_fee_pct, "cancel_fee_pct", minimum=0, maximum=100)
    with store.write_transaction():
        records.ensure_code_available(
            store.conn, "lesson_products", clean_code, "lesson product", "duplicate_product_code"
        )
        store.insert_register(
            actor,
            "lesson_product",
            "INSERT INTO lesson_products(code, name, kind, discipline, "
            "duration_minutes, max_students, price_cents, cancel_fee_pct, "
            "status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)",
            (
                clean_code,
                clean_name,
                clean_kind,
                clean_discipline,
                duration,
                capacity,
                price,
                fee_pct,
                validation.optional_text(notes, "notes"),
            ),
            clean_code,
        )
    return get_product(store.conn, clean_code)


def list_products(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    kind: str | None = None,
    discipline: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab_school.PRODUCT_STATUSES)
    clean_kind = validation.optional_choice(kind, "kind", vocab_school.PRODUCT_KINDS)
    clean_discipline = validation.optional_choice(
        discipline, "discipline", vocab_school.DISCIPLINES
    )
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _SELECT + "WHERE (? IS NULL OR p.status = ?) AND (? IS NULL OR p.kind = ?) "
        "AND (? IS NULL OR p.discipline = ?) "
        "AND (? IS NULL OR p.code LIKE ? ESCAPE '\\' OR p.name LIKE ? ESCAPE '\\') "
        "ORDER BY p.code",
        (clean_status,) * 2 + (clean_kind,) * 2 + (clean_discipline,) * 2 + (pattern,) * 3,
    ).fetchall()
    return [records.row_dict(row, _FIELDS) for row in rows]


def set_product_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab_school.PRODUCT_STATUSES)
    with store.write_transaction():
        product = get_product(store.conn, code)
        records.require_transition(
            vocab_school.PRODUCT_TRANSITIONS,
            str(product["status"]),
            clean_status,
            "lesson product",
            str(product["code"]),
        )
        if int(str(product["bookings_live"])) > 0:
            raise ConflictError(
                f"lesson product {product['code']} still has "
                f"{product['bookings_live']} live booking(s); retire it after them",
                code="product_has_live_bookings",
            )
        store.conn.execute(
            "UPDATE lesson_products SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), product["id"]),
        )
        store.audit(
            actor,
            "status",
            "lesson_product",
            records.record_id(product),
            {"code": product["code"], "from": product["status"], "to": clean_status},
        )
    return get_product(store.conn, code)


def require_bookable(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    product = get_product(conn, code)
    if product["status"] != "active":
        raise ConflictError(
            f"lesson product {product['code']} is {product['status']} and cannot be booked",
            code="product_not_active",
        )
    return product
