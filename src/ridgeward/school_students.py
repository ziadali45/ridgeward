"""Lesson booking students.

school_bookings holds the booking; this module seats the
students on it, guardian details included."""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab_school
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.school_bookings import get_booking
from ridgeward.store import Store

_STUDENT_FIELDS = ("id", "name", "age", "ability_level", "guardian_name", "guardian_phone")


def list_students(conn: records.Connection, booking_id: object) -> list[dict[str, object]]:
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
