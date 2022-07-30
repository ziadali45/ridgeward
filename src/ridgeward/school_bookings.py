"""Lesson bookings and their student rosters.

A booking sells ``students_count`` seats of one product with one
instructor at one start time; its end, per-student price, total, and
cancellation fee percent are snapshotted at sale so later product
changes never rewrite a sold lesson. Live bookings sharing product,
instructor, and start are one group session and share the product
capacity; any other overlap on the instructor's time is refused.
Cancellation is free at least 48 hours before the start and keeps
the snapshotted fee percent inside that window, refunding the rest
to the exact cent.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import (
    records,
    school_common,
    school_instructors,
    school_products,
    timeutil,
    validation,
    vocab_school,
)
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_SELECT = (
    "SELECT b.*, p.code AS product_code, p.name AS product_name, "
    "p.kind AS product_kind, p.discipline AS discipline, "
    "p.duration_minutes AS duration_minutes, "
    "p.max_students AS max_students, i.code AS instructor_code, "
    "m.code AS member_code, m.name AS instructor_name, "
    "(SELECT COUNT(*) FROM lesson_students s WHERE s.booking_id = b.id) "
    "AS students_registered, "
    "(SELECT COALESCE(SUM(o.students_count), 0) FROM lesson_bookings o "
    "WHERE o.product_id = b.product_id AND o.instructor_id = b.instructor_id "
    "AND o.starts_at = b.starts_at AND o.status IN ('booked', 'confirmed')) "
    "AS session_students, "
    "(SELECT COUNT(*) FROM rentals r WHERE r.booking_id = b.id) "
    "AS rentals_total "
    "FROM lesson_bookings b "
    "JOIN lesson_products p ON p.id = b.product_id "
    "JOIN school_instructors i ON i.id = b.instructor_id "
    "JOIN members m ON m.id = i.member_id "
)
_FIELDS = (
    "id",
    "code",
    "product_code",
    "product_name",
    "product_kind",
    "discipline",
    "duration_minutes",
    "max_students",
    "instructor_code",
    "member_code",
    "instructor_name",
    "starts_at",
    "ends_at",
    "students_count",
    "students_registered",
    "session_students",
    "status",
    "price_cents",
    "total_cents",
    "cancel_fee_pct",
    "cancelled_at",
    "cancel_fee_cents",
    "refund_cents",
    "rentals_total",
    "notes",
)
_STUDENT_FIELDS = ("id", "name", "age", "ability_level", "guardian_name", "guardian_phone")

get_booking = records.code_getter(
    _SELECT + "WHERE b.code = ?", _FIELDS, "lesson booking", "booking_not_found"
)


def _session_seats_taken(
    conn: sqlite3.Connection, product_id: object, instructor_id: object, starts_at: str
) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(students_count), 0) FROM lesson_bookings "
        "WHERE product_id = ? AND instructor_id = ? AND starts_at = ? "
        "AND status IN ('booked', 'confirmed')",
        (product_id, instructor_id, starts_at),
    ).fetchone()
    return int(row[0])


def _require_no_overlap(
    conn: sqlite3.Connection,
    instructor: dict[str, object],
    product: dict[str, object],
    starts_at: str,
    ends_at: str,
) -> None:
    """Refuse any occupying booking that is not this same group session."""
    row = conn.execute(
        "SELECT code, starts_at, ends_at FROM lesson_bookings "
        "WHERE instructor_id = ? AND status IN ('booked', 'confirmed', 'completed') "
        "AND starts_at < ? AND ends_at > ? "
        "AND NOT (product_id = ? AND starts_at = ? "
        "AND status IN ('booked', 'confirmed')) "
        "ORDER BY starts_at, code LIMIT 1",
        (instructor["id"], ends_at, starts_at, product["id"], starts_at),
    ).fetchone()
    if row is not None:
        raise ConflictError(
            f"instructor {instructor['code']} already teaches booking {row[0]} "
            f"from {row[1]} to {row[2]}",
            code="instructor_overlap",
        )


def create_booking(
    store: Store,
    actor: str,
    *,
    code: str,
    product_code: str,
    instructor_code: str,
    starts_at: str,
    students_count: int,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "booking code")
    start = timeutil.parse_datetime(validation.require_text(starts_at, "starts_at"), "starts_at")
    seats = validation.require_int(
        students_count, "students_count", minimum=1, maximum=vocab_school.MAX_STUDENTS
    )
    with store.write_transaction():
        product = school_products.require_bookable(store.conn, product_code)
        instructor = school_instructors.require_teachable(
            store.conn,
            instructor_code,
            discipline=str(product["discipline"]),
            kind=str(product["kind"]),
        )
        records.ensure_code_available(
            store.conn, "lesson_bookings", clean_code, "lesson booking", "duplicate_booking_code"
        )
        start_text = timeutil.format_datetime(start)
        end_text = timeutil.format_datetime(
            start + timedelta(minutes=int(str(product["duration_minutes"])))
        )
        _require_no_overlap(store.conn, instructor, product, start_text, end_text)
        taken = _session_seats_taken(store.conn, product["id"], instructor["id"], start_text)
        capacity = int(str(product["max_students"]))
        if taken + seats > capacity:
            raise ConflictError(
                f"lesson session for {product['code']} with instructor "
                f"{instructor['code']} at {start_text} holds {capacity} students; "
                f"{taken} already booked, {seats} requested",
                code="lesson_capacity_exceeded",
            )
        price = int(str(product["price_cents"]))
        store.insert_register(
            actor,
            "lesson_booking",
            "INSERT INTO lesson_bookings(code, product_id, instructor_id, "
            "starts_at, ends_at, students_count, status, price_cents, "
            "total_cents, cancel_fee_pct, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'booked', ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                product["id"],
                instructor["id"],
                start_text,
                end_text,
                seats,
                price,
                price * seats,
                product["cancel_fee_pct"],
                validation.optional_text(notes, "notes"),
            ),
            clean_code,
        )
    return get_booking(store.conn, clean_code)


def list_bookings(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    product_code: str | None = None,
    instructor_code: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab_school.BOOKING_STATUSES)
    product_id = (
        records.record_id(school_products.get_product(conn, product_code)) if product_code else None
    )
    instructor_id = (
        records.record_id(school_instructors.get_instructor(conn, instructor_code))
        if instructor_code
        else None
    )
    start_day, end_day = school_common.date_range(from_on, to_on)
    from_text = timeutil.format_date(start_day) if start_day else None
    to_text = school_common.day_end_text(end_day) if end_day else None
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _SELECT + "WHERE (? IS NULL OR b.status = ?) AND (? IS NULL OR b.product_id = ?) "
        "AND (? IS NULL OR b.instructor_id = ?) "
        "AND (? IS NULL OR b.starts_at >= ?) AND (? IS NULL OR b.starts_at < ?) "
        "AND (? IS NULL OR b.code LIKE ? ESCAPE '\\' "
        "OR p.code LIKE ? ESCAPE '\\' OR i.code LIKE ? ESCAPE '\\') "
        "ORDER BY b.starts_at, b.code",
        (clean_status,) * 2
        + (product_id,) * 2
        + (instructor_id,) * 2
        + (from_text,) * 2
        + (to_text,) * 2
        + (pattern,) * 4,
    ).fetchall()
    return [records.row_dict(row, _FIELDS) for row in rows]


def advance_booking(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    """Confirm, complete, or no-show a booking (cancelling is separate)."""
    clean_status = validation.require_choice(status, "status", vocab_school.BOOKING_STATUSES)
    if clean_status == "cancelled":
        raise ValidationError(
            "use booking-cancel to cancel, so the fee and refund are computed",
            code="use_booking_cancel",
        )
    with store.write_transaction():
        booking = get_booking(store.conn, code)
        records.require_transition(
            vocab_school.BOOKING_TRANSITIONS,
            str(booking["status"]),
            clean_status,
            "lesson booking",
            str(booking["code"]),
        )
        store.conn.execute(
            "UPDATE lesson_bookings SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), booking["id"]),
        )
        store.audit(
            actor,
            "status",
            "lesson_booking",
            records.record_id(booking),
            {"code": booking["code"], "from": booking["status"], "to": clean_status},
        )
    return get_booking(store.conn, code)


def cancel_booking(
    store: Store, actor: str, code: str, *, at: str | None = None
) -> dict[str, object]:
    """Cancel a live booking, keeping the fee or refunding in full."""
    cancelled = school_common.moment(at, "at")
    with store.write_transaction():
        booking = get_booking(store.conn, code)
        if booking["status"] not in vocab_school.BOOKING_LIVE_STATUSES:
            raise ConflictError(
                f"lesson booking {booking['code']} is {booking['status']} and cannot be cancelled",
                code="booking_not_cancellable",
            )
        starts = timeutil.parse_stored_datetime(str(booking["starts_at"]))
        fee, refund, free = school_common.cancel_outcome(
            int(str(booking["total_cents"])),
            int(str(booking["cancel_fee_pct"])),
            starts,
            cancelled,
        )
        store.conn.execute(
            "UPDATE lesson_bookings SET status = 'cancelled', cancelled_at = ?, "
            "cancel_fee_cents = ?, refund_cents = ?, updated_at = ? WHERE id = ?",
            (
                timeutil.format_datetime(cancelled),
                fee,
                refund,
                timeutil.now_stamp(),
                booking["id"],
            ),
        )
        store.audit(
            actor,
            "cancel",
            "lesson_booking",
            records.record_id(booking),
            {
                "code": booking["code"],
                "free": free,
                "fee_cents": fee,
                "refund_cents": refund,
            },
        )
    result = get_booking(store.conn, code)
    result["free_cancellation"] = free
    return result


def list_students(conn: sqlite3.Connection, booking_id: object) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT id, name, age, ability_level, guardian_name, guardian_phone "
        "FROM lesson_students WHERE booking_id = ? ORDER BY id",
        (booking_id,),
    ).fetchall()
    return [records.row_dict(row, _STUDENT_FIELDS) for row in rows]


def add_student(
    store: Store,
    actor: str,
    *,
    booking_code: str,
    name: str,
    age: int,
    ability_level: str,
    guardian_name: str | None = None,
    guardian_phone: str | None = None,
) -> dict[str, object]:
    """Register one named student against a booking's seats.

    A minor (under 18) needs a guardian name and phone; a kids lesson
    takes minors only. The roster may not outgrow the seats sold.
    """
    clean_name = validation.require_text(name, "name", max_length=160)
    clean_age = validation.require_int(
        age, "age", minimum=vocab_school.MIN_STUDENT_AGE, maximum=vocab_school.MAX_STUDENT_AGE
    )
    clean_ability = validation.require_choice(
        ability_level, "ability_level", vocab_school.ABILITY_LEVELS
    )
    clean_guardian = validation.optional_text(guardian_name, "guardian_name", max_length=160)
    clean_phone = validation.optional_text(guardian_phone, "guardian_phone", max_length=40)
    if clean_age < vocab_school.ADULT_AGE and (not clean_guardian or not clean_phone):
        raise ValidationError(
            "a student under 18 needs --guardian-name and --guardian-phone",
            code="guardian_required",
        )
    with store.write_transaction():
        booking = get_booking(store.conn, booking_code)
        if booking["status"] not in vocab_school.BOOKING_LIVE_STATUSES:
            raise ConflictError(
                f"lesson booking {booking['code']} is {booking['status']}; "
                "students register against live bookings only",
                code="booking_not_live",
            )
        if booking["product_kind"] == "kids" and clean_age >= vocab_school.ADULT_AGE:
            raise ConflictError(
                f"kids lesson {booking['product_code']} takes students under "
                f"{vocab_school.ADULT_AGE}, got age {clean_age}",
                code="kids_age_limit",
            )
        if int(str(booking["students_registered"])) >= int(str(booking["students_count"])):
            raise ConflictError(
                f"lesson booking {booking['code']} already registers all "
                f"{booking['students_count']} student(s) it sold",
                code="student_roster_full",
            )
        stamp = timeutil.now_stamp()
        student_id = store.insert_audited(
            actor,
            "create",
            "lesson_student",
            "INSERT INTO lesson_students(booking_id, name, age, ability_level, "
            "guardian_name, guardian_phone, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                booking["id"],
                clean_name,
                clean_age,
                clean_ability,
                clean_guardian,
                clean_phone,
                stamp,
                stamp,
            ),
            {"booking": booking["code"], "name": clean_name},
        )
        row = store.conn.execute(
            "SELECT id, name, age, ability_level, guardian_name, guardian_phone "
            "FROM lesson_students WHERE id = ?",
            (student_id,),
        ).fetchone()
        student = records.row_dict(row, _STUDENT_FIELDS)
    student["booking_code"] = booking["code"]
    student["minor"] = clean_age < vocab_school.ADULT_AGE
    return student
