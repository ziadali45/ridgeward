"""Spa bookings: earned confirmation, buffer, money, settlement."""

from __future__ import annotations

from conftest import Cli, seed_member
from spa_support import (
    DAY,
    as_dict,
    as_list,
    booking_error,
    cancel_booking,
    confirm_booking,
    open_room,
    seed_booking,
    seed_package,
    seed_shift,
    seed_therapist,
    seed_treatment,
    spa_error,
    spa_ok,
    spa_validation_error,
)


def test_booking_money_member_discount_exact(spa_cli: Cli) -> None:
    booking = as_dict(seed_booking(spa_cli, member_discount=True))
    # 9,999 gross, 10 percent is 999.9 rounded half up to 1,000.
    assert (booking["gross_cents"], booking["discount_cents"], booking["total_cents"]) == (
        9999,
        1000,
        8999,
    )
    assert (booking["ends_at"], booking["free_at"]) == (f"{DAY}T10:00:00", f"{DAY}T10:15:00")
    assert as_dict(spa_ok(spa_cli, "booking-show", "BK-01"))["addons"] == []
    assert as_dict(confirm_booking(spa_cli))["status"] == "confirmed"
    completed = as_dict(
        spa_ok(spa_cli, "booking-status", "BK-01", "completed", "--at", f"{DAY}T10:05")
    )
    assert completed["status"] == "completed"
    spa_error(
        spa_cli, "invalid_state_transition", "booking-status", "BK-01", "cancelled", "--reason", "x"
    )


def test_booking_refusals_contraindication_capacity_room_kind(spa_cli: Cli) -> None:
    booking_error(spa_cli, "contraindication_present", conditions="diabetes,pregnancy")
    booking_error(spa_cli, "capacity_exceeded", party_size="3")
    open_room(spa_cli, "SAUNA-01", zone="thermal", kind="sauna", capacity="6")
    booking_error(spa_cli, "room_kind_mismatch", room="SAUNA-01")
    seed_treatment(
        spa_cli,
        "HYDRO30",
        kind="hydro",
        duration_minutes="30",
        price_cents="5000",
        qualification="hydrotherapy",
        contraindications="heart_condition",
    )
    booking_error(spa_cli, "therapist_not_qualified", treatment="HYDRO30")


def test_turnaround_buffer_overlap_exact_boundary(spa_cli: Cli) -> None:
    seed_booking(spa_cli)  # 09:00-10:00 plus 15 buffer, free 10:15
    booking_error(spa_cli, "spa_overlap", "BK-02", guest="Bo Lind", starts_at=f"{DAY}T10:14")
    boundary = as_dict(seed_booking(spa_cli, "BK-02", guest="Bo Lind", starts_at=f"{DAY}T10:15"))
    assert boundary["starts_at"] == f"{DAY}T10:15:00"
    # Before the first booking, ending plus buffer must clear 09:00.
    booking_error(spa_cli, "spa_overlap", "BK-03", guest="Cy Fox", starts_at=f"{DAY}T07:46")
    # 07:45 would clear the buffer but starts before the 08:00 shift.
    booking_error(
        spa_cli, "therapist_not_on_shift", "BK-03", guest="Cy Fox", starts_at=f"{DAY}T07:45"
    )
    # Last slot: treatment plus buffer must end inside the shift.
    booking_error(
        spa_cli, "therapist_not_on_shift", "BK-04", guest="Cy Fox", starts_at=f"{DAY}T14:46"
    )
    last = as_dict(seed_booking(spa_cli, "BK-04", guest="Cy Fox", starts_at=f"{DAY}T14:45"))
    assert last["free_at"] == f"{DAY}T16:00:00"


def test_room_overlap_with_second_therapist(spa_cli: Cli) -> None:
    seed_member(spa_cli, "M-02", certs=())
    seed_therapist(spa_cli, "TH-02", member="M-02")
    seed_shift(spa_cli, "SH-02", therapist="TH-02")
    seed_booking(spa_cli)
    booking_error(
        spa_cli,
        "spa_overlap",
        "BK-02",
        therapist="TH-02",
        guest="Bo Lind",
        starts_at=f"{DAY}T10:10",
    )
    open_room(spa_cli, "RM-02")
    other = as_dict(
        seed_booking(spa_cli, "BK-02", room="RM-02", therapist="TH-02", guest="Bo Lind")
    )
    assert other["room_code"] == "RM-02"


def test_confirmation_is_earned_after_changes(spa_cli: Cli) -> None:
    seed_booking(spa_cli)
    spa_ok(spa_cli, "therapist-update", "TH-01", "--qualifications", "facial")
    spa_error(spa_cli, "therapist_not_qualified", "booking-status", "BK-01", "confirmed")
    spa_ok(spa_cli, "therapist-update", "TH-01", "--qualifications", "massage,facial")
    spa_ok(spa_cli, "therapist-update", "TH-01", "--status", "leave")
    spa_error(spa_cli, "therapist_not_active", "booking-status", "BK-01", "confirmed")
    spa_ok(spa_cli, "therapist-update", "TH-01", "--status", "active")
    spa_ok(spa_cli, "room-update", "RM-01", "--status", "closed", "--reason", "leak")
    spa_error(spa_cli, "room_not_open", "booking-status", "BK-01", "confirmed")
    spa_ok(spa_cli, "room-update", "RM-01", "--status", "open")
    assert as_dict(confirm_booking(spa_cli))["status"] == "confirmed"


def test_cancellation_tiers_exact(spa_cli: Cli) -> None:
    seed_booking(spa_cli)
    free = as_dict(cancel_booking(spa_cli, "BK-01", "2026-01-08T09:00"))
    assert (free["hours_before"], free["fee_pct"]) == (48, 0)
    assert (free["cancellation_fee_cents"], free["refund_cents"]) == (0, 9999)
    seed_booking(spa_cli, "BK-02", guest="Bo Lind")
    quarter = as_dict(cancel_booking(spa_cli, "BK-02", "2026-01-09T09:00"))
    assert (quarter["hours_before"], quarter["fee_pct"]) == (24, 25)
    assert (quarter["cancellation_fee_cents"], quarter["refund_cents"]) == (2500, 7499)
    seed_booking(spa_cli, "BK-03", guest="Cy Fox")
    half = as_dict(cancel_booking(spa_cli, "BK-03", f"{DAY}T08:00", reason="late"))
    assert (half["fee_pct"], half["cancellation_fee_cents"], half["refund_cents"]) == (
        50,
        5000,
        4999,
    )
    seed_booking(spa_cli, "BK-04", guest="Dee Ray")
    spa_error(
        spa_cli,
        "cancellation_after_start",
        "booking-status",
        "BK-04",
        "cancelled",
        "--reason",
        "too late",
        "--at",
        f"{DAY}T09:00",
    )
    spa_validation_error(
        spa_cli,
        "reason_required",
        "booking-status",
        "BK-04",
        "cancelled",
        "--at",
        "2026-01-08T09:00",
    )


def test_no_show_fee_exact_and_history(spa_cli: Cli) -> None:
    seed_booking(spa_cli)
    spa_error(spa_cli, "invalid_state_transition", "booking-status", "BK-01", "no_show")
    confirm_booking(spa_cli)
    settled = as_dict(
        spa_ok(
            spa_cli,
            "booking-status",
            "BK-01",
            "no_show",
            "--reason",
            "never arrived",
            "--at",
            f"{DAY}T09:20",
        )
    )
    # 75 percent of 9,999 is 7,499.25, charged 7,499; refund 2,500.
    assert (settled["fee_pct"], settled["cancellation_fee_cents"], settled["refund_cents"]) == (
        75,
        7499,
        2500,
    )
    later = as_dict(seed_booking(spa_cli, "BK-02", starts_at=f"{DAY}T11:00"))
    assert later["guest_no_shows"] == 1
    listed = as_list(spa_ok(spa_cli, "booking-list", "--status", "no_show"))
    assert [row["code"] for row in listed] == ["BK-01"]
    assert listed[0]["net_cents"] == 7499
    assert listed[0]["discount_kind"] == "none"
    by_therapist = as_list(spa_ok(spa_cli, "booking-list", "--therapist", "TH-01"))
    assert [row["code"] for row in by_therapist] == ["BK-01", "BK-02"]
    by_room = as_list(spa_ok(spa_cli, "booking-list", "--room", "RM-01", "--status", "booked"))
    assert [row["code"] for row in by_room] == ["BK-02"]
    searched = as_list(spa_ok(spa_cli, "booking-list", "--search", "Ana"))
    assert len(searched) == 2


def test_package_redemption_and_return_rules(spa_cli: Cli) -> None:
    package = as_dict(seed_package(spa_cli))
    assert (package["sessions_remaining"], package["value_per_session_cents"]) == (5, 8000)
    booking = as_dict(seed_booking(spa_cli, package="PK-01"))
    assert (booking["discount_kind"], booking["discount_cents"], booking["total_cents"]) == (
        "package",
        9999,
        0,
    )
    assert booking["package_sessions_remaining"] == 4
    cancelled = as_dict(cancel_booking(spa_cli, "BK-01", "2026-01-09T09:00", reason="plans"))
    assert cancelled["package_session_returned"] is True
    assert cancelled["package_sessions_remaining"] == 5
    seed_booking(spa_cli, "BK-02", package="PK-01")
    late = as_dict(cancel_booking(spa_cli, "BK-02", f"{DAY}T08:00", reason="late"))
    assert late["package_session_returned"] is False
    packages = as_list(spa_ok(spa_cli, "package-list", "--guest", "Ana Rey"))
    assert (packages[0]["sessions_used"], packages[0]["sessions_remaining"]) == (1, 4)
    booking_error(
        spa_cli,
        "discount_conflict",
        "BK-03",
        starts_at=f"{DAY}T11:00",
        package="PK-01",
        member_discount=True,
        exit_code=2,
    )
    booking_error(
        spa_cli,
        "package_guest_mismatch",
        "BK-03",
        guest="Bo Lind",
        starts_at=f"{DAY}T11:00",
        package="PK-01",
    )
