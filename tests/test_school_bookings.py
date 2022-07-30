"""Bookings and students: capacity, overlap, cancellation, guardians."""

from __future__ import annotations

from conftest import Cli, answer
from school_support import (
    add_student,
    booking_refused,
    school_error,
    seed_booking,
    seed_product,
    student_refused,
)


def test_booking_exact_totals_and_end(cli: Cli, school: None) -> None:
    created = seed_booking(cli)
    assert created["starts_at"] == "2026-01-15T09:00:00"
    assert created["ends_at"] == "2026-01-15T11:00:00"
    assert created["price_cents"] == 4500
    assert created["total_cents"] == 18000
    assert created["cancel_fee_pct"] == 50
    assert created["session_students"] == 4
    assert created["status"] == "booked"
    assert created["cancel_fee_cents"] is None
    assert created["refund_cents"] is None


def test_group_session_shares_capacity(cli: Cli, school: None) -> None:
    seed_booking(cli, students_count="4")
    second = seed_booking(cli, "BKG-02", students_count="2")
    assert second["session_students"] == 6
    assert second["total_cents"] == 9000
    booking_refused(cli, "lesson_capacity_exceeded", "BKG-03")


def test_single_booking_over_capacity_refused(cli: Cli, school: None) -> None:
    booking_refused(cli, "lesson_capacity_exceeded", students_count="7")


def test_instructor_overlap_refused(cli: Cli, booked: None) -> None:
    booking_refused(
        cli, "instructor_overlap", "BKG-02", product="PRV-01", starts_at="2026-01-15T10:00"
    )
    # Back-to-back at the exact end is not an overlap.
    after = seed_booking(
        cli,
        "BKG-03",
        product="PRV-01",
        starts_at="2026-01-15T11:00",
        students_count="1",
    )
    assert after["ends_at"] == "2026-01-15T12:00:00"
    # A different instructor may teach at the same time.
    other = seed_booking(cli, "BKG-04", instructor="INS-02", students_count="3")
    assert other["session_students"] == 3


def test_cancelled_booking_frees_instructor_and_seats(cli: Cli, school: None) -> None:
    seed_booking(cli, students_count="6")
    cli.ok("school", "booking-cancel", "BKG-01", "--at", "2026-01-10T09:00")
    replacement = seed_booking(cli, "BKG-02", students_count="6")
    assert replacement["session_students"] == 6


def test_discipline_mismatch_refused(cli: Cli, school: None) -> None:
    seed_product(cli, "BRD-01", discipline="snowboard", kind="group", max_students="5")
    booking_refused(
        cli,
        "instructor_discipline_mismatch",
        product="BRD-01",
        instructor="INS-02",
        students_count="2",
    )
    taught = seed_booking(cli, "BKG-02", product="BRD-01", instructor="INS-01", students_count="2")
    assert taught["discipline"] == "snowboard"


def test_race_needs_level2(cli: Cli, school: None) -> None:
    booking_refused(
        cli, "instructor_cert_too_low", product="RAC-01", instructor="INS-02", students_count="5"
    )
    race = seed_booking(cli, "BKG-02", product="RAC-01", instructor="INS-01", students_count="5")
    assert race["total_cents"] == 40000
    assert race["ends_at"] == "2026-01-15T12:00:00"


def test_on_leave_instructor_cannot_take_booking(cli: Cli, school: None) -> None:
    cli.ok("school", "instructor-status", "INS-02", "on_leave")
    booking_refused(cli, "instructor_not_active", instructor="INS-02", students_count="2")


def test_member_standdown_blocks_instructor(cli: Cli, school: None) -> None:
    cli.ok("member", "update", "M-02", "--status", "leave")
    booking_refused(cli, "instructor_not_active", instructor="INS-02", students_count="2")


def test_booking_lifecycle(cli: Cli, booked: None) -> None:
    school_error(cli, "invalid_state_transition", "booking-advance", "BKG-01", "completed")
    confirmed = cli.ok("school", "booking-advance", "BKG-01", "confirmed")
    assert confirmed["status"] == "confirmed"
    completed = cli.ok("school", "booking-advance", "BKG-01", "completed")
    assert completed["status"] == "completed"
    school_error(cli, "invalid_state_transition", "booking-advance", "BKG-01", "no_show")
    shown = cli.ok("school", "instructor-show", "INS-01")
    assert shown["lessons_completed"] == 1
    assert shown["students_taught"] == 4
    assert shown["minutes_taught"] == 120


def test_no_show_from_booked(cli: Cli, booked: None) -> None:
    missed = cli.ok("school", "booking-advance", "BKG-01", "no_show")
    assert missed["status"] == "no_show"
    assert missed["total_cents"] == 18000


def test_advance_to_cancelled_points_at_cancel(cli: Cli, booked: None) -> None:
    school_error(cli, "use_booking_cancel", "booking-advance", "BKG-01", "cancelled", exit_code=2)


def test_free_cancellation_at_48_hours(cli: Cli, booked: None) -> None:
    cancelled = cli.ok("school", "booking-cancel", "BKG-01", "--at", "2026-01-13T09:00")
    assert cancelled["status"] == "cancelled"
    assert cancelled["free_cancellation"] is True
    assert cancelled["cancel_fee_cents"] == 0
    assert cancelled["refund_cents"] == 18000
    assert cancelled["cancelled_at"] == "2026-01-13T09:00:00"


def test_late_cancellation_keeps_fee_percent(cli: Cli, school: None) -> None:
    seed_booking(cli, product="KID-01", students_count="3")
    cancelled = cli.ok("school", "booking-cancel", "BKG-01", "--at", "2026-01-14T09:00")
    # 3 students at 3000 = 9000; kids fee is 25 percent.
    assert cancelled["total_cents"] == 9000
    assert cancelled["free_cancellation"] is False
    assert cancelled["cancel_fee_cents"] == 2250
    assert cancelled["refund_cents"] == 6750


def test_cancellation_fee_rounds_half_up(cli: Cli, school: None) -> None:
    seed_product(cli, "GRP-09", price_cents="4555", cancel_fee_pct="50")
    seed_booking(cli, product="GRP-09", students_count="1")
    cancelled = cli.ok("school", "booking-cancel", "BKG-01", "--at", "2026-01-15T08:00")
    assert cancelled["cancel_fee_cents"] == 2278
    assert cancelled["refund_cents"] == 2277


def test_completed_booking_cannot_cancel(cli: Cli, booked: None) -> None:
    cli.ok("school", "booking-advance", "BKG-01", "confirmed")
    cli.ok("school", "booking-advance", "BKG-01", "completed")
    school_error(
        cli,
        "booking_not_cancellable",
        "booking-cancel",
        "BKG-01",
        "--at",
        "2026-01-16T09:00",
    )


def test_booking_list_filters(cli: Cli, booked: None) -> None:
    seed_booking(
        cli,
        "BKG-02",
        product="PRV-01",
        instructor="INS-02",
        starts_at="2026-01-16T09:00",
        students_count="1",
    )
    by_day = cli.ok("school", "booking-list", "--from-on", "2026-01-16", "--to-on", "2026-01-16")
    assert [row["code"] for row in by_day] == ["BKG-02"]
    by_instructor = cli.ok("school", "booking-list", "--instructor", "INS-01")
    assert [row["code"] for row in by_instructor] == ["BKG-01"]
    by_status = cli.ok("school", "booking-list", "--status", "cancelled")
    assert by_status == []
    school_error(
        cli,
        "invalid_interval",
        "booking-list",
        "--from-on",
        "2026-01-16",
        "--to-on",
        "2026-01-15",
        exit_code=2,
    )


def test_student_registration_and_roster_cap(cli: Cli, school: None) -> None:
    seed_booking(cli, students_count="2")
    first = add_student(cli, name="Ana Adult", age="34", ability_level="advanced")
    assert first["booking_code"] == "BKG-01"
    assert first["minor"] is False
    assert first["guardian_name"] == ""
    add_student(cli, name="Ben Adult", age="41", ability_level="expert")
    student_refused(cli, "student_roster_full", name="Third", age="22")
    shown = cli.ok("school", "booking-show", "BKG-01")
    assert shown["students_registered"] == 2
    students = shown["students"]
    assert [row["name"] for row in students] == ["Ana Adult", "Ben Adult"]
    assert students[0]["ability_level"] == "advanced"


def test_minor_needs_guardian_name_and_phone(cli: Cli, school: None) -> None:
    seed_booking(cli, product="KID-01", students_count="2")
    student_refused(cli, "guardian_required", exit_code=2, name="Kid One", age="9")
    student_refused(
        cli, "guardian_required", exit_code=2, name="Kid One", age="9", guardian_name="Pat Parent"
    )
    kid = add_student(
        cli,
        name="Kid One",
        age="9",
        guardian_name="Pat Parent",
        guardian_phone="+1-555-0100",
    )
    assert kid["minor"] is True
    assert kid["guardian_name"] == "Pat Parent"
    assert kid["guardian_phone"] == "+1-555-0100"


def test_kids_lesson_refuses_adult_student(cli: Cli, school: None) -> None:
    seed_booking(cli, product="KID-01", students_count="2")
    student_refused(cli, "kids_age_limit", name="Grown Up", age="18")


def test_student_age_bounds(cli: Cli, booked: None) -> None:
    student_refused(
        cli, "out_of_range", exit_code=2, name="Toddler", age="2", ability_level="first_time"
    )


def test_student_on_cancelled_booking_refused(cli: Cli, booked: None) -> None:
    cli.ok("school", "booking-cancel", "BKG-01", "--at", "2026-01-10T09:00")
    student_refused(cli, "booking_not_live", name="Late")


def test_unknown_booking_and_product(cli: Cli, school: None) -> None:
    school_error(cli, "booking_not_found", "booking-show", "BKG-99")
    booking_refused(cli, "product_not_found", product="GRP-99")
    payload = answer(cli, 0, "school", "booking-list")
    assert payload == []
