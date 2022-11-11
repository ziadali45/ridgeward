"""Kids carers and attendance: qualifications, ratio gates, pickups."""

from __future__ import annotations

from conftest import Cli, seed_member
from kids_support import (
    DAY,
    as_dict,
    as_list,
    assign_carer,
    check_in,
    kids_answer,
    kids_error,
    kids_ok,
    open_room,
    seed_enrolment,
    seed_programme,
    seed_room,
)


def test_carer_qualifications_by_role(kids_cli: Cli) -> None:
    # Assistant holds first aid only: lead duty is refused.
    kids_error(
        kids_cli,
        "carer_not_qualified",
        "carer-assign",
        room="CUBS",
        member="M-02",
        role="lead",
        duty_date=DAY,
        at=f"{DAY}T08:30",
    )
    assistant = as_dict(assign_carer(kids_cli, "M-02", role="assistant"))
    assert assistant["required_certifications"] == ["first_aid"]
    # No certifications at all: even assistant duty is refused.
    seed_member(kids_cli, "M-03", certs=())
    kids_error(
        kids_cli,
        "carer_not_qualified",
        "carer-assign",
        room="CUBS",
        member="M-03",
        role="assistant",
        duty_date=DAY,
        at=f"{DAY}T08:30",
    )
    # A lead whose tickets expired the day before cannot sign in.
    seed_member(
        kids_cli,
        "M-04",
        certs=("first_aid", "advanced_medical"),
        expires_on="2026-01-09",
    )
    kids_error(
        kids_cli,
        "carer_not_qualified",
        "carer-assign",
        room="CUBS",
        member="M-04",
        role="lead",
        duty_date=DAY,
        at=f"{DAY}T08:30",
    )
    lead = as_dict(assign_carer(kids_cli, "M-01", role="lead"))
    assert lead["required_certifications"] == ["first_aid", "advanced_medical"]
    # Present in Cubs, the lead cannot also be present elsewhere.
    seed_room(kids_cli, "TOTS", name="Tots", age_band="toddler", capacity="12")
    kids_error(
        kids_cli,
        "carer_double_booked",
        "carer-assign",
        room="TOTS",
        member="M-01",
        role="lead",
        duty_date=DAY,
        at=f"{DAY}T08:35",
    )
    carers = as_list(kids_ok(kids_cli, "carer-list", room="CUBS", status="present"))
    assert [row["member_code"] for row in carers] == ["M-01", "M-02"]


def _seed_toddlers(cli: Cli, count: int) -> None:
    seed_room(cli, "TOTS", name="Tots", age_band="toddler", capacity="12")
    seed_programme(
        cli,
        "TOD",
        name="Toddler Day",
        min_age_months="18",
        max_age_months="35",
    )
    for index in range(count):
        seed_enrolment(
            cli,
            f"ENR-{index}",
            programme="TOD",
            room="TOTS",
            child=f"Tot {index}",
            birth_date="2023-06-15",
            guardian=f"Guardian {index}",
        )


def test_check_in_ratio_gate_and_sign_out_guard(kids_cli: Cli) -> None:
    # Four toddlers at 4 per carer open under the lead alone.
    _seed_toddlers(kids_cli, 4)
    kids_error(kids_cli, "room_not_open", "check-in", "ENR-0", at=f"{DAY}T09:05")
    open_room(kids_cli, "TOTS")
    # A fifth enrolment lands after opening; check-in re-gates.
    seed_enrolment(
        kids_cli,
        "ENR-4",
        programme="TOD",
        room="TOTS",
        child="Tot 4",
        birth_date="2023-06-15",
        guardian="Guardian 4",
    )
    for index in range(4):
        check_in(kids_cli, f"ENR-{index}")
    kids_error(kids_cli, "ratio_not_met", "check-in", "ENR-4", at=f"{DAY}T09:10")
    kids_error(kids_cli, "already_checked_in", "check-in", "ENR-0", at=f"{DAY}T09:10")
    # The lead cannot sign out from under four present toddlers.
    kids_error(
        kids_cli,
        "ratio_not_met",
        "carer-sign-out",
        room="TOTS",
        member="M-01",
        duty_date=DAY,
        at=f"{DAY}T10:00",
    )
    # Nor can the room close over them.
    assert kids_cli.error("kids", "room-status", "TOTS", "closed") == "room_occupied"
    assign_carer(kids_cli, "M-02", room="TOTS", role="assistant", at=f"{DAY}T09:15")
    fifth = as_dict(check_in(kids_cli, "ENR-4", at=f"{DAY}T09:20"))
    assert fifth["status"] == "present"
    present = as_list(kids_answer(kids_cli, 1, "attendance-list", status="present"))
    assert len(present) == 5


def test_check_out_only_to_authorised_pickup(kids_cli: Cli) -> None:
    seed_enrolment(kids_cli)
    open_room(kids_cli)
    check_in(kids_cli)
    kids_ok(
        kids_cli,
        "pickup-add",
        enrolment="ENR-01",
        name="Gran Rey",
        relationship="grandparent",
    )
    kids_ok(
        kids_cli,
        "pickup-remove",
        enrolment="ENR-01",
        name="Gran Rey",
        reason="moved away",
    )
    # Unknown and removed collectors are both refused; child stays.
    for collector in ("Stranger", "Gran Rey"):
        kids_error(
            kids_cli,
            "pickup_not_authorised",
            "check-out",
            "ENR-01",
            pickup=collector,
            at=f"{DAY}T16:00",
        )
    present = as_list(kids_answer(kids_cli, 1, "attendance-list", status="present"))
    assert len(present) == 1
    # The guardian collects at 17:16: 491 minutes, 16 late, 2 blocks.
    out = as_dict(kids_ok(kids_cli, "check-out", "ENR-01", pickup="ana rey", at=f"{DAY}T17:16"))
    assert out["pickup_name"] == "Ana Rey"
    assert out["minutes_present"] == 491
    assert (out["late_minutes"], out["late_blocks"], out["late_fee_cents"]) == (16, 2, 1000)
    kids_error(
        kids_cli,
        "already_checked_out",
        "check-out",
        "ENR-01",
        pickup="Ana Rey",
        at=f"{DAY}T17:20",
    )


def test_late_blocks_per_started_quarter_hour(kids_cli: Cli) -> None:
    open_room(kids_cli)
    cases = (
        ("ENR-01", "Mia Rey", "Ana Rey", f"{DAY}T17:01", 1, 1, 500),
        ("ENR-02", "Leo Rey", "Jo Fox", f"{DAY}T17:15", 15, 1, 500),
        ("ENR-03", "Ivy Rey", "Sam Fox", f"{DAY}T17:00", 0, 0, 0),
    )
    for code, child, guardian, _at, _late, _blocks, _fee in cases:
        seed_enrolment(kids_cli, code, child=child, guardian=guardian)
        check_in(kids_cli, code)
    for code, _child, guardian, at, late, blocks, fee in cases:
        out = as_dict(kids_ok(kids_cli, "check-out", code, pickup=guardian, at=at))
        assert (out["late_minutes"], out["late_blocks"], out["late_fee_cents"]) == (
            late,
            blocks,
            fee,
        )
        assert out["minutes_present"] == 475 + late
    # With nobody present the lead may sign out and the room close.
    signed_out = as_dict(
        kids_ok(
            kids_cli,
            "carer-sign-out",
            room="CUBS",
            member="M-01",
            duty_date=DAY,
            at=f"{DAY}T17:30",
        )
    )
    assert signed_out["status"] == "signed_out"
    room = as_dict(kids_cli.ok("kids", "room-status", "CUBS", "closed"))
    assert room["status"] == "closed"
