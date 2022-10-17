"""Tour bookings, waiver flow, equipment kit, and incident log."""

from __future__ import annotations

from conftest import Cli, flags
from tour_support import (
    DAY,
    as_dict,
    as_list,
    seed_booking,
    seed_departure,
    seed_product,
    seed_tour_base,
    tour_answer,
    tour_error,
    tour_ok,
)


def test_booking_money_discounts_and_capacity(cli: Cli) -> None:
    seed_tour_base(cli)
    pair = as_dict(seed_booking(cli))
    assert (pair["gross_cents"], pair["discount_cents"], pair["total_cents"]) == (
        50000,
        0,
        50000,
    )
    assert pair["waiver_signed"] is True
    tour_error(
        cli,
        "capacity_exceeded",
        "booking-add",
        "BK-BIG",
        *flags(
            departure="DEP-01",
            guest="Big Party",
            party_size="7",
            ability_level="expert",
            youngest_age="30",
            waiver_signed=True,
        ),
    )
    six = as_dict(seed_booking(cli, "BK-06", guest="Six Pack", party_size="6"))
    # 6 x 25000 = 150000 gross, 5 percent group discount, full tour.
    assert (six["gross_cents"], six["discount_pct"], six["discount_cents"]) == (
        150000,
        5,
        7500,
    )
    assert six["total_cents"] == 142500
    departure = as_dict(tour_ok(cli, "departure-show", "DEP-01"))
    assert (departure["live_guests"], departure["seats_left"], departure["is_full"]) == (
        8,
        0,
        True,
    )
    assert departure["occupancy_pct_x10"] == 1000


def test_discount_rounding_and_ten_percent_tier(cli: Cli) -> None:
    seed_tour_base(cli)
    seed_product(cli, "ODD", price_cents="9999", capacity="20")
    seed_departure(cli, "DEP-ODD", product="ODD", starts_at="2026-01-11T09:00")
    six = as_dict(seed_booking(cli, "BK-ODD", departure="DEP-ODD", party_size="6"))
    # 59994 gross; 5 percent is 2999.7, rounded half up to 3000.
    assert (six["gross_cents"], six["discount_cents"], six["total_cents"]) == (
        59994,
        3000,
        56994,
    )
    eight = as_dict(
        seed_booking(cli, "BK-EIGHT", departure="DEP-ODD", guest="Eight", party_size="8")
    )
    assert (eight["discount_pct"], eight["discount_cents"], eight["total_cents"]) == (
        10,
        7999,
        71993,
    )


def test_ability_age_and_waiver_gates(cli: Cli) -> None:
    seed_tour_base(cli)
    tour_error(
        cli,
        "ability_below_required",
        "booking-add",
        "BK-LOW",
        *flags(
            departure="DEP-01",
            guest="New Skier",
            party_size="2",
            ability_level="beginner",
            youngest_age="30",
        ),
    )
    tour_error(
        cli,
        "below_min_age",
        "booking-add",
        "BK-KID",
        *flags(
            departure="DEP-01",
            guest="Young Family",
            party_size="2",
            ability_level="expert",
            youngest_age="15",
        ),
    )
    unsigned = as_dict(seed_booking(cli, waiver_signed=False))
    assert unsigned["waiver_signed"] is False
    tour_error(cli, "waiver_required", "booking-check-in", "BK-01")
    tour_ok(cli, "booking-waiver", "BK-01", "--at", "2026-01-09T18:30")
    tour_error(cli, "no_changes", "booking-waiver", "BK-01", exit_code=2)
    tour_error(cli, "departure_not_confirmed", "booking-check-in", "BK-01")
    tour_ok(cli, "departure-status", "DEP-01", "confirmed")
    # A confirmed departure takes only waiver-signed new bookings.
    tour_error(
        cli,
        "waiver_required",
        "booking-add",
        "BK-LATE",
        *flags(
            departure="DEP-01",
            guest="Late",
            party_size="1",
            ability_level="expert",
            youngest_age="40",
        ),
    )
    checked = as_dict(tour_ok(cli, "booking-check-in", "BK-01", "--at", f"{DAY}T08:45"))
    assert (checked["status"], checked["checked_in_at"]) == ("checked_in", f"{DAY}T08:45:00")


def test_cancellation_tiers_exact(cli: Cli) -> None:
    seed_tour_base(cli)
    for code in ("BK-A", "BK-B", "BK-C", "BK-D"):
        seed_booking(cli, code, guest=f"Guest {code}", party_size="1")
    free = as_dict(
        tour_ok(
            cli, "booking-cancel", "BK-A", "--reason", "plans changed", "--at", "2026-01-07T09:00"
        )
    )
    assert (free["hours_before"], free["fee_pct"]) == (72, 0)
    assert (free["cancellation_fee_cents"], free["refund_cents"]) == (0, 25000)
    quarter = as_dict(
        tour_ok(cli, "booking-cancel", "BK-B", "--reason", "sick", "--at", "2026-01-09T09:00")
    )
    assert (quarter["hours_before"], quarter["fee_pct"]) == (24, 25)
    assert (quarter["cancellation_fee_cents"], quarter["refund_cents"]) == (6250, 18750)
    half = as_dict(
        tour_ok(cli, "booking-cancel", "BK-C", "--reason", "car trouble", "--at", f"{DAY}T08:00")
    )
    assert (half["hours_before"], half["fee_pct"]) == (1, 50)
    assert (half["cancellation_fee_cents"], half["refund_cents"]) == (12500, 12500)
    tour_error(
        cli,
        "cancellation_after_start",
        "booking-cancel",
        "BK-D",
        "--reason",
        "too late",
        "--at",
        f"{DAY}T09:00",
    )
    tour_error(cli, "reason_required", "booking-cancel", "BK-D", exit_code=2)


def test_no_show_keeps_total_and_follows_guest(cli: Cli) -> None:
    seed_tour_base(cli)
    seed_booking(cli, guest="Ghost Guest")
    seed_booking(cli, "BK-02", guest="Present Guest")
    tour_ok(cli, "departure-status", "DEP-01", "confirmed")
    ghost = as_dict(
        tour_ok(
            cli, "booking-no-show", "BK-01", "--reason", "never arrived", "--at", f"{DAY}T09:05"
        )
    )
    assert (ghost["status"], ghost["cancellation_fee_cents"], ghost["refund_cents"]) == (
        "no_show",
        50000,
        0,
    )
    seed_departure(cli, "DEP-02", starts_at="2026-01-11T09:00")
    again = as_dict(
        seed_booking(cli, "BK-03", departure="DEP-02", guest="Ghost Guest", party_size="1")
    )
    assert again["guest_no_shows"] == 1


def test_equipment_issue_return_and_loss_fee(cli: Cli) -> None:
    seed_tour_base(cli)
    seed_booking(cli, party_size="4")
    tour_error(
        cli,
        "booking_not_checked_in",
        "equipment-issue",
        "--booking",
        "BK-01",
        "--beacon",
        "4",
    )
    tour_ok(cli, "departure-status", "DEP-01", "confirmed")
    tour_ok(cli, "booking-check-in", "BK-01", "--at", f"{DAY}T08:40")
    tour_error(cli, "equipment_empty", "equipment-issue", "--booking", "BK-01", exit_code=2)
    tour_error(
        cli,
        "out_of_range",
        "equipment-issue",
        "--booking",
        "BK-01",
        "--beacon",
        "5",
        exit_code=2,
    )
    issue = as_dict(
        tour_ok(
            cli,
            "equipment-issue",
            "--booking",
            "BK-01",
            "--beacon",
            "4",
            "--shovel",
            "2",
            "--probe",
            "4",
            "--at",
            f"{DAY}T08:50",
        )
    )
    assert (issue["status"], issue["outstanding_total"], issue["loss_fee_cents"]) == (
        "issued",
        10,
        0,
    )
    tour_error(
        cli,
        "equipment_already_issued",
        "equipment-issue",
        "--booking",
        "BK-01",
        "--beacon",
        "1",
    )
    partial = as_dict(
        tour_ok(
            cli,
            "equipment-return",
            "--booking",
            "BK-01",
            "--beacon-returned",
            "3",
            "--shovel-returned",
            "2",
            "--probe-returned",
            "4",
            "--at",
            f"{DAY}T13:10",
        )
    )
    assert (partial["beacon_outstanding"], partial["outstanding_total"]) == (1, 1)
    assert partial["status"] == "issued"
    tour_answer(cli, 1, "equipment-list", "--outstanding-only")
    tour_error(
        cli,
        "return_exceeds_issued",
        "equipment-return",
        "--booking",
        "BK-01",
        "--beacon-returned",
        "2",
    )
    closed = as_dict(
        tour_ok(
            cli,
            "equipment-return",
            "--booking",
            "BK-01",
            "--beacon-lost",
            "1",
            "--at",
            f"{DAY}T15:00",
        )
    )
    assert (closed["status"], closed["loss_fee_cents"], closed["outstanding_total"]) == (
        "returned",
        25000,
        0,
    )
    assert tour_answer(cli, 0, "equipment-list", "--outstanding-only") == []
    shown = as_dict(tour_ok(cli, "booking-show", "BK-01"))
    assert shown["loss_fee_cents"] == 25000
    assert len(as_list(shown["equipment"])) == 1


def test_incident_and_turnaround_log(cli: Cli) -> None:
    seed_tour_base(cli)
    seed_booking(cli, party_size="4")
    tour_error(
        cli,
        "departure_not_started",
        "incident-add",
        "INC-00",
        *flags(
            departure="DEP-01",
            kind="weather",
            severity="minor",
            description="Too early to log",
        ),
    )
    tour_ok(cli, "departure-status", "DEP-01", "confirmed")
    tour_ok(cli, "booking-check-in", "BK-01", "--at", f"{DAY}T08:40")
    tour_ok(cli, "departure-status", "DEP-01", "departed")
    tour_error(
        cli,
        "turnaround_minutes_required",
        "incident-add",
        "INC-01",
        *flags(
            departure="DEP-01",
            kind="turnaround",
            severity="moderate",
            description="Wind slab on the ridge",
        ),
        exit_code=2,
    )
    logged = as_dict(
        tour_ok(
            cli,
            "incident-add",
            "INC-01",
            *flags(
                departure="DEP-01",
                kind="turnaround",
                severity="moderate",
                description="Wind slab on the ridge",
                occurred_at=f"{DAY}T11:20",
                guests_affected="4",
                turnaround_minutes="35",
            ),
        )
    )
    assert (logged["kind"], logged["turnaround_minutes"], logged["guests_affected"]) == (
        "turnaround",
        35,
        4,
    )
    tour_error(
        cli,
        "out_of_range",
        "incident-add",
        "INC-02",
        *flags(
            departure="DEP-01",
            kind="medical",
            severity="serious",
            description="Too many guests",
            guests_affected="9",
        ),
        exit_code=2,
    )
    tour_ok(
        cli,
        "incident-add",
        "INC-02",
        *flags(
            departure="DEP-01",
            kind="medical",
            severity="serious",
            description="Knee injury, sled out",
            occurred_at=f"{DAY}T12:05",
            guests_affected="1",
        ),
    )
    serious = as_list(tour_answer(cli, 1, "incident-list", "--departure", "DEP-01"))
    assert [row["code"] for row in serious] == ["INC-01", "INC-02"]
    minor = as_list(tour_answer(cli, 0, "incident-list", "--kind", "turnaround"))
    assert [row["code"] for row in minor] == ["INC-01"]
