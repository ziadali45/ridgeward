"""School equipment rentals: charges, returns, and damage."""

from conftest import Cli, flags
from school_support import (
    rental_refused,
    school_error,
    school_validation_error,
    seed_item,
    seed_rental,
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
    school_validation_error(
        cli, "invalid_interval", "rental-in", "RNT-01", "--in-at", "2026-01-15T07:00"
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
