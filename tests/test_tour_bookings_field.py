"""Tour bookings, waiver flow, equipment kit, and incident log."""

from __future__ import annotations

from conftest import Cli, flags
from tour_support import (
    DAY,
    as_dict,
    as_list,
    booking_flags,
    check_in,
    confirm_departure,
    incident_flags,
    seed_booking,
    seed_departure,
    seed_incident,
    seed_product,
    tour_answer,
    tour_error,
    tour_ok,
)


def test_booking_money_discounts_and_capacity(tour_cli: Cli) -> None:
    pair = as_dict(seed_booking(tour_cli))
    assert (pair["gross_cents"], pair["discount_cents"], pair["total_cents"]) == (50000, 0, 50000)
    assert pair["waiver_signed"] is True
    big = booking_flags(
        guest="Big Party", party_size="7", ability_level="expert", youngest_age="30"
    )
    tour_error(tour_cli, "capacity_exceeded", "booking-add", "BK-BIG", *big)
    six = as_dict(seed_booking(tour_cli, "BK-06", guest="Six Pack", party_size="6"))
    # 6 x 25000 = 150000 gross, 5 percent group discount, full tour.
    assert (six["gross_cents"], six["discount_pct"], six["discount_cents"]) == (150000, 5, 7500)
    assert six["total_cents"] == 142500
    departure = as_dict(tour_ok(tour_cli, "departure-show", "DEP-01"))
    assert (departure["live_guests"], departure["seats_left"], departure["is_full"]) == (8, 0, True)
    assert departure["occupancy_pct_x10"] == 1000


def test_discount_rounding_and_ten_percent_tier(tour_cli: Cli) -> None:
    seed_product(tour_cli, "ODD", price_cents="9999", capacity="20")
    seed_departure(tour_cli, "DEP-ODD", product="ODD", starts_at="2026-01-11T09:00")
    six = as_dict(seed_booking(tour_cli, "BK-ODD", departure="DEP-ODD", party_size="6"))
    # 59994 gross; 5 percent is 2999.7, rounded half up to 3000.
    assert (six["gross_cents"], six["discount_cents"], six["total_cents"]) == (59994, 3000, 56994)
    eight = as_dict(
        seed_booking(tour_cli, "BK-EIGHT", departure="DEP-ODD", guest="Eight", party_size="8")
    )
    assert (eight["discount_pct"], eight["discount_cents"], eight["total_cents"]) == (
        10,
        7999,
        71993,
    )


def test_ability_age_and_waiver_gates(tour_cli: Cli) -> None:
    low = booking_flags(guest="New Skier", ability_level="beginner", youngest_age="30")
    tour_error(tour_cli, "ability_below_required", "booking-add", "BK-LOW", *low)
    kid = booking_flags(guest="Young Family", ability_level="expert", youngest_age="15")
    tour_error(tour_cli, "below_min_age", "booking-add", "BK-KID", *kid)
    unsigned = as_dict(seed_booking(tour_cli, waiver_signed=False))
    assert unsigned["waiver_signed"] is False
    tour_error(tour_cli, "waiver_required", "booking-check-in", "BK-01")
    tour_ok(tour_cli, "booking-waiver", "BK-01", "--at", "2026-01-09T18:30")
    tour_error(tour_cli, "no_changes", "booking-waiver", "BK-01", exit_code=2)
    tour_error(tour_cli, "departure_not_confirmed", "booking-check-in", "BK-01")
    confirm_departure(tour_cli)
    # A confirmed departure takes only waiver-signed new bookings.
    late = booking_flags(
        guest="Late", party_size="1", ability_level="expert", youngest_age="40", waiver_signed=False
    )
    tour_error(tour_cli, "waiver_required", "booking-add", "BK-LATE", *late)
    checked = as_dict(tour_ok(tour_cli, "booking-check-in", "BK-01", "--at", f"{DAY}T08:45"))
    assert (checked["status"], checked["checked_in_at"]) == ("checked_in", f"{DAY}T08:45:00")


def test_cancellation_tiers_exact(tour_cli: Cli) -> None:
    for code in ("BK-A", "BK-B", "BK-C", "BK-D"):
        seed_booking(tour_cli, code, guest=f"Guest {code}", party_size="1")
    free = as_dict(
        tour_ok(
            tour_cli,
            "booking-cancel",
            "BK-A",
            "--reason",
            "plans changed",
            "--at",
            "2026-01-07T09:00",
        )
    )
    assert (free["hours_before"], free["fee_pct"]) == (72, 0)
    assert (free["cancellation_fee_cents"], free["refund_cents"]) == (0, 25000)
    quarter = as_dict(
        tour_ok(tour_cli, "booking-cancel", "BK-B", "--reason", "sick", "--at", "2026-01-09T09:00")
    )
    assert (quarter["hours_before"], quarter["fee_pct"]) == (24, 25)
    assert (quarter["cancellation_fee_cents"], quarter["refund_cents"]) == (6250, 18750)
    half = as_dict(
        tour_ok(
            tour_cli, "booking-cancel", "BK-C", "--reason", "car trouble", "--at", f"{DAY}T08:00"
        )
    )
    assert (half["hours_before"], half["fee_pct"]) == (1, 50)
    assert (half["cancellation_fee_cents"], half["refund_cents"]) == (12500, 12500)
    tour_error(
        tour_cli,
        "cancellation_after_start",
        "booking-cancel",
        "BK-D",
        "--reason",
        "too late",
        "--at",
        f"{DAY}T09:00",
    )
    tour_error(tour_cli, "reason_required", "booking-cancel", "BK-D", exit_code=2)


def test_no_show_keeps_total_and_follows_guest(tour_cli: Cli) -> None:
    seed_booking(tour_cli, guest="Ghost Guest")
    seed_booking(tour_cli, "BK-02", guest="Present Guest")
    confirm_departure(tour_cli)
    ghost = as_dict(
        tour_ok(
            tour_cli,
            "booking-no-show",
            "BK-01",
            "--reason",
            "never arrived",
            "--at",
            f"{DAY}T09:05",
        )
    )
    assert (ghost["status"], ghost["cancellation_fee_cents"], ghost["refund_cents"]) == (
        "no_show",
        50000,
        0,
    )
    seed_departure(tour_cli, "DEP-02", starts_at="2026-01-11T09:00")
    again = as_dict(
        seed_booking(tour_cli, "BK-03", departure="DEP-02", guest="Ghost Guest", party_size="1")
    )
    assert again["guest_no_shows"] == 1


def test_equipment_issue_return_and_loss_fee(tour_cli: Cli) -> None:
    seed_booking(tour_cli, party_size="4")
    tour_error(
        tour_cli, "booking_not_checked_in", "equipment-issue", "--booking", "BK-01", "--beacon", "4"
    )
    confirm_departure(tour_cli)
    check_in(tour_cli)
    tour_error(tour_cli, "equipment_empty", "equipment-issue", "--booking", "BK-01", exit_code=2)
    tour_error(
        tour_cli,
        "out_of_range",
        "equipment-issue",
        "--booking",
        "BK-01",
        "--beacon",
        "5",
        exit_code=2,
    )
    kit = flags(booking="BK-01", beacon="4", shovel="2", probe="4", at=f"{DAY}T08:50")
    issue = as_dict(tour_ok(tour_cli, "equipment-issue", *kit))
    assert (issue["status"], issue["outstanding_total"], issue["loss_fee_cents"]) == (
        "issued",
        10,
        0,
    )
    tour_error(
        tour_cli,
        "equipment_already_issued",
        "equipment-issue",
        "--booking",
        "BK-01",
        "--beacon",
        "1",
    )
    back = flags(
        booking="BK-01",
        beacon_returned="3",
        shovel_returned="2",
        probe_returned="4",
        at=f"{DAY}T13:10",
    )
    partial = as_dict(tour_ok(tour_cli, "equipment-return", *back))
    assert (partial["beacon_outstanding"], partial["outstanding_total"]) == (1, 1)
    assert partial["status"] == "issued"
    tour_answer(tour_cli, 1, "equipment-list", "--outstanding-only")
    tour_error(
        tour_cli,
        "return_exceeds_issued",
        "equipment-return",
        "--booking",
        "BK-01",
        "--beacon-returned",
        "2",
    )
    lost = flags(booking="BK-01", beacon_lost="1", at=f"{DAY}T15:00")
    closed = as_dict(tour_ok(tour_cli, "equipment-return", *lost))
    assert (closed["status"], closed["loss_fee_cents"], closed["outstanding_total"]) == (
        "returned",
        25000,
        0,
    )
    assert tour_answer(tour_cli, 0, "equipment-list", "--outstanding-only") == []
    shown = as_dict(tour_ok(tour_cli, "booking-show", "BK-01"))
    assert shown["loss_fee_cents"] == 25000
    assert len(as_list(shown["equipment"])) == 1


def test_incident_and_turnaround_log(tour_cli: Cli) -> None:
    seed_booking(tour_cli, party_size="4")
    early = incident_flags(kind="weather", severity="minor", description="Too early")
    tour_error(tour_cli, "departure_not_started", "incident-add", "INC-00", *early)
    confirm_departure(tour_cli)
    check_in(tour_cli)
    tour_ok(tour_cli, "departure-status", "DEP-01", "departed")
    tour_error(
        tour_cli,
        "turnaround_minutes_required",
        "incident-add",
        "INC-01",
        *incident_flags(),
        exit_code=2,
    )
    logged = as_dict(
        seed_incident(
            tour_cli, occurred_at=f"{DAY}T11:20", guests_affected="4", turnaround_minutes="35"
        )
    )
    assert (logged["kind"], logged["turnaround_minutes"], logged["guests_affected"]) == (
        "turnaround",
        35,
        4,
    )
    too_many = incident_flags(
        kind="medical", severity="serious", description="Too many", guests_affected="9"
    )
    tour_error(tour_cli, "out_of_range", "incident-add", "INC-02", *too_many, exit_code=2)
    seed_incident(
        tour_cli,
        "INC-02",
        kind="medical",
        severity="serious",
        description="Knee injury, sled out",
        occurred_at=f"{DAY}T12:05",
        guests_affected="1",
    )
    serious = as_list(tour_answer(tour_cli, 1, "incident-list", "--departure", "DEP-01"))
    assert [row["code"] for row in serious] == ["INC-01", "INC-02"]
    minor = as_list(tour_answer(tour_cli, 0, "incident-list", "--kind", "turnaround"))
    assert [row["code"] for row in minor] == ["INC-01"]
