"""Tour products and departures: snapshots, vehicles, earned confirm."""

from __future__ import annotations

from conftest import Cli, flags, seed_member
from tour_support import (
    DAY,
    as_dict,
    as_list,
    seed_booking,
    seed_departure,
    seed_guide,
    seed_product,
    seed_snowcat,
    seed_tour_base,
    tour_error,
    tour_ok,
)


def test_product_register_update_and_retire(cli: Cli) -> None:
    seed_guide(cli)
    product = as_dict(seed_product(cli, name="Powder Day"))
    assert (product["kind"], product["duration_minutes"], product["capacity"]) == (
        "guided_ski",
        240,
        8,
    )
    assert (product["price_cents"], product["min_age"], product["status"]) == (25000, 16, "active")
    tour_error(
        cli,
        "duplicate_product_code",
        "product-add",
        "POWDER",
        *flags(name="Again", kind="night", duration_minutes="60", capacity="4", price_cents="9000"),
    )
    tour_error(
        cli,
        "out_of_range",
        "product-add",
        "BAD",
        *flags(name="Bad", kind="night", duration_minutes="10", capacity="4", price_cents="9000"),
        exit_code=2,
    )
    updated = as_dict(
        tour_ok(cli, "product-update", "POWDER", "--price-cents", "26000", "--capacity", "10")
    )
    assert (updated["price_cents"], updated["capacity"]) == (26000, 10)
    tour_error(cli, "no_changes", "product-update", "POWDER", "--capacity", "10", exit_code=2)
    retired = as_dict(tour_ok(cli, "product-update", "POWDER", "--status", "retired"))
    assert retired["status"] == "retired"
    tour_error(
        cli,
        "product_retired",
        "departure-add",
        "DEP-X",
        *flags(product="POWDER", guide="M-01", starts_at=f"{DAY}T09:00"),
    )
    listed = as_list(tour_ok(cli, "product-list", "--status", "retired"))
    assert [row["code"] for row in listed] == ["POWDER"]


def test_departure_snapshots_and_overlap_rules(cli: Cli) -> None:
    seed_tour_base(cli)
    departure = as_dict(tour_ok(cli, "departure-show", "DEP-01"))
    assert (departure["starts_at"], departure["ends_at"]) == (
        f"{DAY}T09:00:00",
        f"{DAY}T13:00:00",
    )
    assert (departure["capacity"], departure["seats_left"], departure["is_full"]) == (8, 8, False)
    assert departure["guide_qualified"] is True
    assert departure["guide_missing_certs"] == []
    # Resizing the product does not rewrite the scheduled departure.
    tour_ok(cli, "product-update", "POWDER", "--capacity", "20", "--duration-minutes", "60")
    again = as_dict(tour_ok(cli, "departure-show", "DEP-01"))
    assert (again["capacity"], again["duration_minutes"]) == (8, 240)
    # The same guide cannot overlap, but a touching window is fine.
    tour_error(
        cli,
        "departure_overlap",
        "departure-add",
        "DEP-02",
        *flags(product="POWDER", guide="M-01", starts_at=f"{DAY}T12:59"),
    )
    touching = as_dict(seed_departure(cli, "DEP-03", starts_at=f"{DAY}T13:00"))
    # The new departure snapshots the updated 60-minute duration.
    assert touching["ends_at"] == f"{DAY}T14:00:00"


def test_snowcat_vehicle_rules(cli: Cli) -> None:
    seed_guide(cli)
    seed_product(cli, "CAT-TOUR", kind="snowcat", ability_level="first_time", min_age="6")
    tour_error(
        cli,
        "vehicle_required",
        "departure-add",
        "DEP-C1",
        *flags(product="CAT-TOUR", guide="M-01", starts_at=f"{DAY}T13:00"),
    )
    cli.ok("fleet", "vehicle-add", "SM-01", "--name", "Sled", "--kind", "snowmobile")
    tour_error(
        cli,
        "vehicle_not_snowcat",
        "departure-add",
        "DEP-C1",
        *flags(product="CAT-TOUR", guide="M-01", starts_at=f"{DAY}T13:00", vehicle="SM-01"),
    )
    cli.ok(
        "fleet",
        "vehicle-add",
        "CAT-02",
        "--name",
        "Shop Cat",
        "--kind",
        "snowcat",
        "--status",
        "maintenance",
    )
    tour_error(
        cli,
        "vehicle_not_in_service",
        "departure-add",
        "DEP-C1",
        *flags(product="CAT-TOUR", guide="M-01", starts_at=f"{DAY}T13:00", vehicle="CAT-02"),
    )
    seed_product(cli, "SHOE", kind="snowshoe", ability_level="beginner")
    cli.ok("fleet", "vehicle-add", "CAT-01", "--name", "Big Cat", "--kind", "snowcat")
    tour_error(
        cli,
        "vehicle_not_applicable",
        "departure-add",
        "DEP-S1",
        *flags(product="SHOE", guide="M-01", starts_at=f"{DAY}T09:00", vehicle="CAT-01"),
    )
    departure = as_dict(
        seed_departure(
            cli, "DEP-C1", product="CAT-TOUR", starts_at=f"{DAY}T13:00", vehicle="CAT-01"
        )
    )
    assert (departure["vehicle_code"], departure["vehicle_status"]) == ("CAT-01", "in_service")


def test_confirmation_is_earned(cli: Cli) -> None:
    seed_tour_base(cli)
    # No manifest yet: confirmation refused.
    tour_error(cli, "departure_no_bookings", "departure-status", "DEP-01", "confirmed")
    seed_booking(cli, waiver_signed=False)
    tour_error(cli, "waiver_incomplete", "departure-status", "DEP-01", "confirmed")
    tour_ok(cli, "booking-waiver", "BK-01", "--at", "2026-01-09T18:00")
    confirmed = as_dict(tour_ok(cli, "departure-status", "DEP-01", "confirmed"))
    assert confirmed["status"] == "confirmed"
    # Weather hold needs a reason and returns through scheduled.
    tour_error(cli, "reason_required", "departure-status", "DEP-01", "weather_hold", exit_code=2)
    held = as_dict(
        tour_ok(cli, "departure-status", "DEP-01", "weather_hold", "--reason", "wind 90 km/h")
    )
    assert (held["status"], held["status_reason"]) == ("weather_hold", "wind 90 km/h")
    tour_error(cli, "invalid_state_transition", "departure-status", "DEP-01", "confirmed")
    resumed = as_dict(tour_ok(cli, "departure-status", "DEP-01", "scheduled"))
    assert resumed["status"] == "scheduled"
    tour_ok(cli, "departure-status", "DEP-01", "confirmed")


def test_unqualified_and_expired_guides_cannot_confirm(cli: Cli) -> None:
    seed_member(cli, "M-02", certs=("patrol", "first_aid"))
    seed_guide(cli)
    seed_product(cli)
    departure = as_dict(seed_departure(cli, "DEP-02", guide="M-02"))
    assert departure["guide_qualified"] is False
    assert departure["guide_missing_certs"] == ["avalanche_level_2"]
    seed_booking(cli, departure="DEP-02")
    tour_error(cli, "guide_not_qualified", "departure-status", "DEP-02", "confirmed")
    # A certification expiring before the departure date is missing.
    seed_member(
        cli,
        "M-03",
        certs=("patrol", "first_aid", "avalanche_level_2"),
        expires_on="2026-01-09",
    )
    expiring = as_dict(seed_departure(cli, "DEP-03", guide="M-03", starts_at="2026-01-11T09:00"))
    assert expiring["guide_missing_certs"] == ["patrol", "first_aid", "avalanche_level_2"]


def test_departure_cancel_refunds_every_live_booking(cli: Cli) -> None:
    seed_tour_base(cli)
    seed_booking(cli, party_size="6")  # 150000 gross, 5% off, 142500 total
    seed_booking(cli, "BK-02", guest="Bo Lind", party_size="2", waiver_signed=False)
    cancelled = as_dict(
        tour_ok(cli, "departure-status", "DEP-01", "cancelled", "--reason", "avalanche danger high")
    )
    assert cancelled["status"] == "cancelled"
    assert cancelled["refund_cents"] == 142500 + 50000
    bookings = as_list(tour_ok(cli, "booking-list", "--departure", "DEP-01"))
    assert [
        (b["code"], b["status"], b["refund_cents"], b["cancellation_fee_cents"]) for b in bookings
    ] == [
        ("BK-01", "cancelled", 142500, 0),
        ("BK-02", "cancelled", 50000, 0),
    ]
    tour_error(
        cli,
        "departure_not_bookable",
        "booking-add",
        "BK-03",
        *flags(
            departure="DEP-01",
            guest="Cy",
            party_size="1",
            ability_level="expert",
            youngest_age="30",
        ),
    )


def test_depart_and_complete_need_checked_in_manifest(cli: Cli) -> None:
    seed_tour_base(cli)
    seed_snowcat(cli)
    seed_booking(cli)
    tour_ok(cli, "departure-status", "DEP-01", "confirmed")
    tour_error(cli, "manifest_not_checked_in", "departure-status", "DEP-01", "departed")
    tour_ok(cli, "booking-check-in", "BK-01", "--at", f"{DAY}T08:40")
    departed = as_dict(tour_ok(cli, "departure-status", "DEP-01", "departed"))
    assert departed["checked_in_guests"] == 2
    completed = as_dict(tour_ok(cli, "departure-status", "DEP-01", "completed"))
    assert completed["status"] == "completed"
    tour_error(
        cli,
        "invalid_state_transition",
        "departure-status",
        "DEP-01",
        "cancelled",
        "--reason",
        "too late",
    )
