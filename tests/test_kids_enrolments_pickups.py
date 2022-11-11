"""Kids enrolments and pickups: exact age, sibling money, authority."""

from __future__ import annotations

from conftest import Cli
from kids_support import (
    DAY,
    as_dict,
    as_list,
    kids_error,
    kids_ok,
    seed_enrolment,
    seed_programme,
    seed_room,
)


def test_exact_age_months_at_programme_bounds(kids_cli: Cli) -> None:
    # Born 10 Jan 2023: exactly 36 months on the session date.
    youngest = as_dict(seed_enrolment(kids_cli, "ENR-Y", birth_date="2023-01-10"))
    assert youngest["age_months"] == 36
    assert youngest["age_band"] == "preschool"
    # One day younger is 35 months and refused on exact bounds.
    kids_error(
        kids_cli,
        "age_out_of_bounds",
        "enrolment-add",
        "ENR-X",
        programme="FULL",
        room="CUBS",
        child="Too Young",
        birth_date="2023-01-11",
        session_date=DAY,
        guardian="Pat Young",
    )
    # Born 10 Feb 2020: exactly 71 months, the oldest admitted.
    oldest = as_dict(
        seed_enrolment(
            kids_cli, "ENR-O", child="Old Kid", birth_date="2020-02-10", guardian="Pat Old"
        )
    )
    assert oldest["age_months"] == 71
    kids_error(
        kids_cli,
        "age_out_of_bounds",
        "enrolment-add",
        "ENR-Z",
        programme="FULL",
        room="CUBS",
        child="Too Old",
        birth_date="2020-01-10",
        session_date=DAY,
        guardian="Pat Old",
    )


def test_age_band_must_match_room(kids_cli: Cli) -> None:
    seed_room(kids_cli, "TOTS", name="Tots", age_band="toddler", capacity="12")
    # 54 months fits the programme but not the toddler room.
    kids_error(
        kids_cli,
        "age_band_mismatch",
        "enrolment-add",
        "ENR-01",
        programme="FULL",
        room="TOTS",
        child="Mia Rey",
        birth_date="2021-06-15",
        session_date=DAY,
        guardian="Ana Rey",
    )


def test_sibling_discount_exact_cents(kids_cli: Cli) -> None:
    first = as_dict(seed_enrolment(kids_cli, "ENR-01"))
    assert (first["discount_pct"], first["discount_cents"], first["total_cents"]) == (
        0,
        0,
        10000,
    )
    second = as_dict(seed_enrolment(kids_cli, "ENR-02", child="Leo Rey"))
    assert (second["discount_pct"], second["discount_cents"], second["total_cents"]) == (
        10,
        1000,
        9000,
    )
    third = as_dict(seed_enrolment(kids_cli, "ENR-03", child="Ivy Rey"))
    assert (third["discount_pct"], third["discount_cents"], third["total_cents"]) == (
        15,
        1500,
        8500,
    )
    # Another guardian's first child pays full again.
    other = as_dict(seed_enrolment(kids_cli, "ENR-04", child="Sam Fox", guardian="Jo Fox"))
    assert other["total_cents"] == 10000


def test_sibling_discount_rounds_half_up(kids_cli: Cli) -> None:
    seed_programme(kids_cli, "ODD", name="Odd Price", price_cents="9999")
    seed_enrolment(kids_cli, "ENR-01", programme="ODD")
    sibling = as_dict(seed_enrolment(kids_cli, "ENR-02", programme="ODD", child="Leo Rey"))
    # 10 percent of 9,999 is 999.9, charged as 1,000.
    assert sibling["discount_cents"] == 1000
    assert sibling["total_cents"] == 8999


def test_room_full_and_duplicate_child(kids_cli: Cli) -> None:
    seed_room(kids_cli, "NOOK", name="Nook", capacity="1")
    seed_enrolment(kids_cli, "ENR-01", room="NOOK")
    kids_error(
        kids_cli,
        "room_full",
        "enrolment-add",
        "ENR-02",
        programme="FULL",
        room="NOOK",
        child="Leo Rey",
        birth_date="2021-06-15",
        session_date=DAY,
        guardian="Ana Rey",
    )
    kids_error(
        kids_cli,
        "duplicate_enrolment",
        "enrolment-add",
        "ENR-03",
        programme="FULL",
        room="CUBS",
        child="mia rey",
        birth_date="2021-06-15",
        session_date=DAY,
        guardian="Ana Rey",
    )


def test_allergies_and_medical_notes_ride_along(kids_cli: Cli) -> None:
    enrolment = as_dict(
        seed_enrolment(
            kids_cli,
            allergies="peanuts",
            medical_notes="inhaler in bag",
            guardian_contact="555-0100",
        )
    )
    assert enrolment["allergies"] == "peanuts"
    assert enrolment["medical_notes"] == "inhaler in bag"
    assert enrolment["guardian_contact"] == "555-0100"
    shown = as_dict(kids_ok(kids_cli, "enrolment-show", "ENR-01"))
    assert shown["pickups"] == []
    assert shown["attendance"] == []
    assert shown["incidents"] == []


def test_cancellation_tiers_exact(kids_cli: Cli) -> None:
    seed_enrolment(kids_cli, "ENR-01")
    kids_error(
        kids_cli, "reason_required", "enrolment-cancel", "ENR-01", exit_code=2, at=f"{DAY}T08:00"
    )
    # A day ahead: free, the whole 10,000 comes back.
    cancelled = as_dict(
        kids_ok(kids_cli, "enrolment-cancel", "ENR-01", reason="sick", at="2026-01-09T08:00")
    )
    assert cancelled["status"] == "cancelled"
    assert (cancelled["cancellation_fee_cents"], cancelled["refund_cents"]) == (0, 10000)
    seed_enrolment(kids_cli, "ENR-02", child="Leo Rey")
    # On the day: half kept, half refunded, summing to the total.
    same_day = as_dict(
        kids_ok(kids_cli, "enrolment-cancel", "ENR-02", reason="sick", at=f"{DAY}T08:00")
    )
    assert (same_day["cancellation_fee_cents"], same_day["refund_cents"]) == (5000, 5000)
    seed_enrolment(kids_cli, "ENR-03", child="Ivy Rey")
    kids_error(
        kids_cli,
        "cancellation_after_session",
        "enrolment-cancel",
        "ENR-03",
        reason="late",
        at="2026-01-11T08:00",
    )


def test_pickup_authority_lifecycle(kids_cli: Cli) -> None:
    seed_enrolment(kids_cli)
    pickup = as_dict(
        kids_ok(
            kids_cli,
            "pickup-add",
            enrolment="ENR-01",
            name="Gran Rey",
            relationship="grandparent",
            phone="555-0101",
        )
    )
    assert pickup["status"] == "active"
    assert pickup["relationship"] == "grandparent"
    kids_error(kids_cli, "duplicate_pickup", "pickup-add", enrolment="ENR-01", name="gran rey")
    kids_error(kids_cli, "pickup_is_guardian", "pickup-add", enrolment="ENR-01", name="Ana Rey")
    kids_error(
        kids_cli,
        "reason_required",
        "pickup-remove",
        exit_code=2,
        enrolment="ENR-01",
        name="Gran Rey",
    )
    removed = as_dict(
        kids_ok(
            kids_cli,
            "pickup-remove",
            enrolment="ENR-01",
            name="Gran Rey",
            reason="moved away",
        )
    )
    assert removed["status"] == "removed"
    # A removed pickup may be authorised afresh.
    again = as_dict(kids_ok(kids_cli, "pickup-add", enrolment="ENR-01", name="Gran Rey"))
    assert again["status"] == "active"
    shown = as_dict(kids_ok(kids_cli, "enrolment-show", "ENR-01"))
    statuses = [row["status"] for row in as_list(shown["pickups"])]
    assert statuses == ["removed", "active"]
    assert shown["pickups_count"] == 1
