"""Rentals, damage, overdue, and the school reports."""

from __future__ import annotations

from conftest import Cli, answer, flags
from school_support import (
    rental_refused,
    school_error,
    seed_booking,
    seed_item,
    seed_rental,
    seed_school_base,
)


def test_item_registration_and_list(cli: Cli, school: None) -> None:
    boots = seed_item(cli, "BOT-01", kind="boots", size="27.5", daily_rate_cents="1500")
    assert boots["status"] == "available"
    assert boots["rentals_total"] == 0
    assert boots["current_rental_code"] is None
    helmets = cli.ok("school", "item-list", "--kind", "helmet")
    assert [row["code"] for row in helmets] == ["HEL-01"]
    assert helmets[0]["daily_rate_cents"] == 700
    by_size = cli.ok("school", "item-list", "--size", "170cm")
    assert [row["code"] for row in by_size] == ["SKI-01"]


def test_item_status_moves(cli: Cli, school: None) -> None:
    held = cli.ok("school", "item-status", "SKI-01", "maintenance")
    assert held["status"] == "maintenance"
    rental_refused(cli, "item_not_available")
    back = cli.ok("school", "item-status", "SKI-01", "available")
    assert back["status"] == "available"
    school_error(cli, "invalid_state_transition", "item-status", "SKI-01", "rented")
    retired = cli.ok("school", "item-status", "HEL-01", "retired")
    assert retired["status"] == "retired"
    school_error(cli, "invalid_state_transition", "item-status", "HEL-01", "available")


def test_walk_in_rental_exact_charge_per_started_period(cli: Cli, school: None) -> None:
    out = seed_rental(cli)
    assert out["status"] == "out"
    assert out["booking_code"] is None
    assert out["daily_rate_cents"] == 2500
    assert out["due_at"] == "2026-01-16T08:00:00"
    assert out["total_cents"] is None
    item = cli.ok("school", "item-list", "--status", "rented")
    assert item[0]["current_rental_code"] == "RNT-01"
    # 25 hours out is two started 24-hour periods.
    returned = cli.ok("school", "rental-in", "RNT-01", "--in-at", "2026-01-16T09:00")
    assert returned["status"] == "returned"
    assert returned["periods"] == 2
    assert returned["charge_cents"] == 5000
    assert returned["damage_cents"] == 0
    assert returned["total_cents"] == 5000
    assert returned["overdue_minutes"] == 60
    available = cli.ok("school", "item-list", "--status", "available")
    assert {row["code"] for row in available} == {"SKI-01", "HEL-01"}


def test_exactly_24_hours_is_one_period(cli: Cli, school: None) -> None:
    seed_rental(cli, item="HEL-01")
    returned = cli.ok("school", "rental-in", "RNT-01", "--in-at", "2026-01-16T08:00")
    assert returned["periods"] == 1
    assert returned["charge_cents"] == 700
    assert returned["overdue_minutes"] == 0


def test_booking_linked_rental_defaults_customer(cli: Cli, booked: None) -> None:
    out = cli.ok(
        "school",
        "rental-out",
        "RNT-01",
        *flags(item="SKI-01", booking="BKG-01", out_at="2026-01-15T08:30"),
    )
    assert out["booking_code"] == "BKG-01"
    assert out["customer_name"] == "booking BKG-01"
    assert out["due_at"] == "2026-01-16T08:30:00"
    shown = cli.ok("school", "booking-show", "BKG-01")
    assert shown["rentals_total"] == 1
    rentals = shown["rentals"]
    assert [row["code"] for row in rentals] == ["RNT-01"]


def test_walk_in_needs_customer_name(cli: Cli, school: None) -> None:
    rental_refused(cli, "missing_field", exit_code=2, customer_name=None)


def test_rental_against_cancelled_booking_refused(cli: Cli, booked: None) -> None:
    cli.ok("school", "booking-cancel", "BKG-01", "--at", "2026-01-10T09:00")
    rental_refused(cli, "booking_cancelled", booking="BKG-01")


def test_rental_interval_validation(cli: Cli, school: None) -> None:
    rental_refused(cli, "invalid_interval", exit_code=2, due_at="2026-01-15T08:00")
    seed_rental(cli)
    school_error(
        cli,
        "invalid_interval",
        "rental-in",
        "RNT-01",
        "--in-at",
        "2026-01-15T07:00",
        exit_code=2,
    )


def test_double_return_refused(cli: Cli, rented: None) -> None:
    cli.ok("school", "rental-in", "RNT-01", "--in-at", "2026-01-15T20:00")
    school_error(cli, "rental_not_out", "rental-in", "RNT-01", "--in-at", "2026-01-15T21:00")


def test_rented_item_cannot_go_out_twice(cli: Cli, rented: None) -> None:
    rental_refused(
        cli, "item_not_available", "RNT-02", customer_name="Second", out_at="2026-01-15T09:00"
    )
    school_error(cli, "invalid_state_transition", "item-status", "SKI-01", "maintenance")


def test_damage_while_out_and_after_return(cli: Cli, rented: None) -> None:
    first = cli.ok(
        "school",
        "rental-damage",
        *flags(
            rental="RNT-01",
            description="Edge nick",
            charge_cents="1200",
            reported_at="2026-01-15T18:00",
        ),
    )
    assert first["rental_damage_cents"] == 1200
    assert first["rental_total_cents"] is None
    returned = cli.ok("school", "rental-in", "RNT-01", "--in-at", "2026-01-16T08:00")
    assert returned["charge_cents"] == 2500
    assert returned["damage_cents"] == 1200
    assert returned["total_cents"] == 3700
    second = cli.ok(
        "school",
        "rental-damage",
        *flags(
            rental="RNT-01",
            description="Cracked binding found at inspection",
            charge_cents="800",
            reported_at="2026-01-16T10:00",
        ),
    )
    assert second["rental_damage_cents"] == 2000
    assert second["rental_total_cents"] == 4500
    shown = cli.ok("school", "rental-show", "RNT-01")
    assert shown["damage_reports"] == 2
    damage = shown["damage"]
    assert [row["charge_cents"] for row in damage] == [1200, 800]
    item = cli.ok("school", "item-list", "--kind", "skis")
    assert item[0]["revenue_cents"] == 4500
    assert item[0]["damage_cents_total"] == 2000


def test_overdue_report_exits_one_with_accrued(cli: Cli, rented: None) -> None:
    seed_rental(
        cli,
        "RNT-02",
        item="HEL-01",
        out_at="2026-01-15T08:00",
        due_at="2026-01-17T08:00",
    )
    quiet = answer(cli, 0, "school", "overdue", "--as-of", "2026-01-16T08:00")
    assert quiet == []
    late = answer(cli, 1, "school", "overdue", "--as-of", "2026-01-16T20:00")
    assert len(late) == 1
    assert late[0]["code"] == "RNT-01"
    assert late[0]["overdue_minutes"] == 720
    assert late[0]["periods_so_far"] == 2
    assert late[0]["accrued_cents"] == 5000
    listed = answer(
        cli,
        1,
        "school",
        "rental-list",
        "--overdue-only",
        "--as-of",
        "2026-01-16T20:00",
    )
    assert [row["code"] for row in listed] == ["RNT-01"]


def _seed_report_day(cli: Cli) -> None:
    """2026-01-15: group 4 + group 2 same session, private, one cancel."""
    seed_school_base(cli)
    seed_booking(cli, students_count="4")
    seed_booking(cli, "BKG-02", students_count="2")
    seed_booking(
        cli,
        "BKG-03",
        product="PRV-01",
        starts_at="2026-01-15T13:00",
        students_count="1",
    )
    seed_booking(
        cli,
        "BKG-04",
        product="KID-01",
        instructor="INS-02",
        starts_at="2026-01-15T09:00",
        students_count="3",
    )
    cli.ok("school", "booking-cancel", "BKG-04", "--at", "2026-01-14T09:00")
    cli.ok("school", "booking-advance", "BKG-01", "confirmed")
    cli.ok("school", "booking-advance", "BKG-01", "completed")


def test_summary_exact_day(cli: Cli) -> None:
    _seed_report_day(cli)
    seed_rental(cli)
    summary = answer(
        cli, 0, "school", "summary", "--on", "2026-01-15", "--as-of", "2026-01-15T20:00"
    )
    assert summary["bookings"] == 4
    assert summary["students"] == 10
    assert summary["bookings_live"] == 2
    assert summary["bookings_completed"] == 1
    assert summary["bookings_cancelled"] == 1
    # Group session counted once: 120 group + 60 private.
    assert summary["sessions"] == 2
    assert summary["instructor_minutes"] == 180
    assert summary["instructors_teaching"] == 1
    # Gross: 18000 + 9000 + 12000; kids fee 25% of 9000 kept.
    assert summary["lesson_gross_cents"] == 39000
    assert summary["cancel_fees_cents"] == 2250
    assert summary["refunds_cents"] == 6750
    assert summary["lesson_net_cents"] == 41250
    assert summary["rental_items_by_status"] == {"available": 1, "rented": 1}
    assert summary["rental_available_by_kind"] == {"helmet": 1}
    assert summary["rentals_out"] == 1
    assert summary["rentals_overdue"] == 0
    assert summary["attention"] == 0


def test_summary_attention_on_overdue(cli: Cli, rented: None) -> None:
    summary = answer(
        cli, 1, "school", "summary", "--on", "2026-01-16", "--as-of", "2026-01-16T09:00"
    )
    assert summary["rentals_overdue"] == 1
    assert summary["attention"] == 1
    assert summary["bookings"] == 0


def test_revenue_by_product_exact(cli: Cli) -> None:
    _seed_report_day(cli)
    seed_rental(cli)
    cli.ok("school", "rental-in", "RNT-01", "--in-at", "2026-01-16T09:00")
    report = cli.ok("school", "revenue", "--by", "product")
    rows = report["rows"]
    by_code = {row["product_code"]: row for row in rows}
    assert by_code["GRP-01"]["bookings"] == 2
    assert by_code["GRP-01"]["students"] == 6
    assert by_code["GRP-01"]["gross_cents"] == 27000
    assert by_code["GRP-01"]["net_cents"] == 27000
    assert by_code["GRP-01"]["completed"] == 1
    assert by_code["PRV-01"]["gross_cents"] == 12000
    assert by_code["KID-01"]["gross_cents"] == 0
    assert by_code["KID-01"]["cancel_fees_cents"] == 2250
    assert by_code["KID-01"]["refunds_cents"] == 6750
    assert by_code["KID-01"]["net_cents"] == 2250
    totals = report["totals"]
    assert totals["net_cents"] == 41250
    assert report["rentals_returned"] == 1
    assert report["rental_charge_cents"] == 5000
    assert report["rental_total_cents"] == 5000
    assert report["combined_net_cents"] == 46250


def test_revenue_by_day_and_window(cli: Cli) -> None:
    _seed_report_day(cli)
    seed_booking(
        cli,
        "BKG-05",
        instructor="INS-02",
        starts_at="2026-01-17T09:00",
        students_count="2",
    )
    report = cli.ok(
        "school",
        "revenue",
        "--by",
        "day",
        "--from-on",
        "2026-01-15",
        "--to-on",
        "2026-01-17",
    )
    rows = report["rows"]
    assert [row["day"] for row in rows] == ["2026-01-15", "2026-01-17"]
    assert rows[0]["net_cents"] == 41250
    assert rows[1]["gross_cents"] == 9000
    assert rows[1]["students"] == 2
    windowed = cli.ok("school", "revenue", "--by", "day", "--from-on", "2026-01-16")
    window_rows = windowed["rows"]
    assert [row["day"] for row in window_rows] == ["2026-01-17"]


def test_workload_per_instructor(cli: Cli) -> None:
    _seed_report_day(cli)
    rows = cli.ok("school", "workload", "--from-on", "2026-01-15", "--to-on", "2026-01-15")
    assert [row["instructor_code"] for row in rows] == ["INS-01", "INS-02"]
    lead, second = rows
    assert lead["bookings"] == 3
    assert lead["students"] == 7
    assert lead["sessions"] == 2
    assert lead["minutes"] == 180
    assert lead["completed"] == 1
    assert lead["live"] == 2
    assert lead["gross_cents"] == 39000
    assert second["bookings"] == 1
    assert second["cancelled"] == 1
    assert second["sessions"] == 0
    assert second["minutes"] == 0
    assert second["gross_cents"] == 0


def test_empty_reports(cli: Cli, school: None) -> None:
    report = cli.ok("school", "revenue")
    assert report["rows"] == []
    totals = report["totals"]
    assert totals["net_cents"] == 0
    assert report["combined_net_cents"] == 0
    rows = cli.ok("school", "workload")
    assert len(rows) == 2
    assert all(row["minutes"] == 0 for row in rows)
