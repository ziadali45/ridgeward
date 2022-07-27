"""Instructors and lesson products: registration rules and status."""

from __future__ import annotations

from conftest import Cli, flags, seed_member
from school_support import (
    booking_refused,
    instructor_refused,
    product_refused,
    school_error,
    seed_instructor,
    seed_product,
)


def test_instructor_registration_exact_fields(cli: Cli) -> None:
    seed_member(cli, "M-01")
    created = seed_instructor(cli)
    assert created["code"] == "INS-01"
    assert created["member_code"] == "M-01"
    assert created["member_name"] == "Member M-01"
    assert created["cert_level"] == "level3"
    assert created["languages"] == "en,de"
    assert created["disciplines"] == "ski,snowboard"
    assert created["status"] == "active"
    assert created["bookings_total"] == 0
    assert created["minutes_taught"] == 0


def test_instructor_requires_active_member(cli: Cli) -> None:
    seed_member(cli, "M-01")
    cli.ok("member", "update", "M-01", "--status", "inactive")
    instructor_refused(cli, "member_not_active")


def test_instructor_unknown_member_is_not_found(cli: Cli) -> None:
    instructor_refused(cli, "member_not_found", member="M-99")


def test_one_instructor_per_member(cli: Cli, school: None) -> None:
    instructor_refused(
        cli, "member_already_instructor", "INS-09", languages="fr", disciplines="telemark"
    )


def test_duplicate_instructor_code_refused(cli: Cli, school: None) -> None:
    seed_member(cli, "M-03")
    instructor_refused(cli, "duplicate_instructor_code", member="M-03", cert_level="level1")


def test_instructor_csv_vocabularies_validated(cli: Cli) -> None:
    seed_member(cli, "M-01")
    instructor_refused(cli, "invalid_choice", exit_code=2, languages="en,xx")
    instructor_refused(cli, "duplicate_choice", exit_code=2, disciplines="ski,ski")
    instructor_refused(cli, "invalid_choice", exit_code=2, languages="en,,de")


def test_instructor_list_filters(cli: Cli, school: None) -> None:
    by_discipline = cli.ok("school", "instructor-list", "--discipline", "snowboard")
    assert [row["code"] for row in by_discipline] == ["INS-01"]
    by_language = cli.ok("school", "instructor-list", "--language", "de")
    assert [row["code"] for row in by_language] == ["INS-01"]
    by_cert = cli.ok("school", "instructor-list", "--cert-level", "level1")
    assert [row["code"] for row in by_cert] == ["INS-02"]
    by_search = cli.ok("school", "instructor-list", "--search", "M-02")
    assert [row["code"] for row in by_search] == ["INS-02"]
    none = cli.ok("school", "instructor-list", "--language", "ja")
    assert none == []


def test_instructor_status_flow_and_live_booking_hold(cli: Cli, booked: None) -> None:
    school_error(cli, "instructor_has_live_bookings", "instructor-status", "INS-01", "inactive")
    on_leave = cli.ok("school", "instructor-status", "INS-01", "on_leave")
    assert on_leave["status"] == "on_leave"
    assert on_leave["bookings_live"] == 1
    back = cli.ok("school", "instructor-status", "INS-01", "active")
    assert back["status"] == "active"
    school_error(cli, "invalid_state_transition", "instructor-status", "INS-01", "active")


def test_instructor_retirement_is_terminal(cli: Cli, school: None) -> None:
    retired = cli.ok("school", "instructor-status", "INS-02", "retired")
    assert retired["status"] == "retired"
    school_error(cli, "invalid_state_transition", "instructor-status", "INS-02", "active")


def test_instructor_show_includes_bookings(cli: Cli, booked: None) -> None:
    shown = cli.ok("school", "instructor-show", "INS-01")
    assert shown["bookings_total"] == 1
    assert shown["bookings_live"] == 1
    bookings = shown["bookings"]
    assert [row["code"] for row in bookings] == ["BKG-01"]
    assert bookings[0]["total_cents"] == 18000


def test_product_registration_exact_fields(cli: Cli) -> None:
    created = seed_product(cli, "GRP-09", price_cents="4550", cancel_fee_pct="40")
    assert created["kind"] == "group"
    assert created["discipline"] == "ski"
    assert created["duration_minutes"] == 120
    assert created["max_students"] == 6
    assert created["price_cents"] == 4550
    assert created["cancel_fee_pct"] == 40
    assert created["status"] == "active"
    assert created["gross_cents"] == 0


def test_product_default_cancel_fee_is_fifty(cli: Cli) -> None:
    created = cli.ok(
        "school",
        "product-add",
        "GRP-09",
        *flags(
            name="Default Fee",
            kind="group",
            discipline="ski",
            duration_minutes="60",
            max_students="4",
            price_cents="1000",
        ),
    )
    assert created["cancel_fee_pct"] == 50


def test_private_product_holds_exactly_one(cli: Cli) -> None:
    product_refused(
        cli,
        "private_capacity",
        "PRV-09",
        name="Semi Private",
        kind="private",
        max_students="2",
        price_cents="9000",
    )


def test_product_bounds_refused(cli: Cli) -> None:
    product_refused(cli, "out_of_range", name="Too Short", duration_minutes="15")
    product_refused(cli, "out_of_range", name="Free", price_cents="0")
    product_refused(cli, "out_of_range", name="Steep Fee", cancel_fee_pct="101")


def test_product_list_filters(cli: Cli, school: None) -> None:
    kids = cli.ok("school", "product-list", "--kind", "kids")
    assert [row["code"] for row in kids] == ["KID-01"]
    assert kids[0]["price_cents"] == 3000
    searched = cli.ok("school", "product-list", "--search", "RAC")
    assert [row["code"] for row in searched] == ["RAC-01"]
    snowboard = cli.ok("school", "product-list", "--discipline", "snowboard")
    assert snowboard == []


def test_product_retire_blocked_by_live_booking(cli: Cli, booked: None) -> None:
    school_error(cli, "product_has_live_bookings", "product-status", "GRP-01", "retired")
    cli.ok("school", "booking-cancel", "BKG-01", "--at", "2026-01-10T09:00")
    retired = cli.ok("school", "product-status", "GRP-01", "retired")
    assert retired["status"] == "retired"
    assert retired["bookings_total"] == 1
    school_error(cli, "invalid_state_transition", "product-status", "GRP-01", "active")


def test_retired_product_cannot_be_booked(cli: Cli, school: None) -> None:
    cli.ok("school", "product-status", "PRV-01", "retired")
    booking_refused(cli, "product_not_active", "BKG-09", product="PRV-01")


def test_mutations_require_actor(cli: Cli, school: None) -> None:
    code, _payload, _err = cli.json("school", "instructor-status", "INS-02", "on_leave", actor=None)
    assert code == 2
