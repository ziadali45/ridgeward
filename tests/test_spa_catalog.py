"""Spa rooms, treatments, therapists, shifts, and pool water."""

from __future__ import annotations

from conftest import Cli, seed_member
from spa_support import (
    DAY,
    as_dict,
    as_list,
    flag_error,
    open_room,
    room_refused,
    seed_room,
    seed_shift,
    seed_therapist,
    seed_treatment,
    shift_refused,
    spa_answer,
    spa_error,
    spa_ok,
    spa_validation_error,
    therapist_refused,
    treatment_refused,
    water_check,
)


def test_room_register_open_close_and_retire(cli: Cli) -> None:
    room = as_dict(seed_room(cli, name="Alpine Room"))
    assert (room["zone"], room["kind"], room["capacity"], room["status"]) == (
        "quiet",
        "treatment",
        2,
        "closed",
    )
    room_refused(
        cli, "duplicate_room_code", "RM-01", name="Again", zone="dry", kind="sauna", capacity="4"
    )
    room_refused(
        cli,
        "out_of_range",
        "RM-02",
        exit_code=2,
        name="Huge",
        zone="dry",
        kind="sauna",
        capacity="41",
    )
    assert as_dict(spa_ok(cli, "room-update", "RM-01", "--status", "open"))["status"] == "open"
    spa_validation_error(cli, "no_changes", "room-update", "RM-01", "--status", "open")
    spa_validation_error(cli, "reason_required", "room-update", "RM-01", "--status", "closed")
    closed = as_dict(
        spa_ok(cli, "room-update", "RM-01", "--status", "closed", "--reason", "deep clean")
    )
    assert (closed["status"], closed["status_reason"]) == ("closed", "deep clean")
    spa_ok(cli, "room-update", "RM-01", "--status", "maintenance", "--reason", "tiles")
    spa_error(cli, "invalid_state_transition", "room-update", "RM-01", "--status", "open")
    spa_ok(cli, "room-update", "RM-01", "--status", "closed", "--reason", "fixed")
    retired = as_dict(
        spa_ok(cli, "room-update", "RM-01", "--status", "retired", "--reason", "converted")
    )
    assert retired["status"] == "retired"
    assert [row["code"] for row in as_list(spa_ok(cli, "room-list", "--status", "retired"))] == [
        "RM-01"
    ]


def test_treatment_register_update_and_retire(cli: Cli) -> None:
    treatment = as_dict(seed_treatment(cli, name="Alpine Massage"))
    assert treatment["contraindications"] == ["pregnancy", "hypertension"]
    assert (treatment["duration_minutes"], treatment["price_cents"]) == (60, 9999)
    treatment_refused(
        cli, "invalid_choice", "BAD", exit_code=2, contraindications="pregnancy,unknown_thing"
    )
    updated = as_dict(
        spa_ok(
            cli, "treatment-update", "MASS60", "--price-cents", "12000", "--duration-minutes", "75"
        )
    )
    assert (updated["price_cents"], updated["duration_minutes"]) == (12000, 75)
    spa_validation_error(cli, "no_changes", "treatment-update", "MASS60", "--price-cents", "12000")
    assert (
        as_dict(spa_ok(cli, "treatment-update", "MASS60", "--contraindications", ""))[
            "contraindications"
        ]
        == []
    )
    assert (
        as_dict(spa_ok(cli, "treatment-update", "MASS60", "--status", "retired"))["status"]
        == "retired"
    )
    spa_error(cli, "invalid_state_transition", "treatment-update", "MASS60", "--status", "active")
    listed = as_list(spa_ok(cli, "treatment-list", "--qualification", "massage"))
    assert [row["code"] for row in listed] == ["MASS60"]


def test_therapist_link_qualifications_and_status(cli: Cli) -> None:
    seed_member(cli, certs=())
    therapist = as_dict(seed_therapist(cli))
    assert therapist["qualifications"] == ["massage", "facial"]
    assert (therapist["member_code"], therapist["turnaround_minutes"]) == ("M-01", 15)
    therapist_refused(cli, "duplicate_therapist_member", "TH-02")
    flag_error(
        cli,
        "duplicate_choice",
        "therapist-update",
        "TH-01",
        exit_code=2,
        qualifications="massage,massage",
    )
    assert as_dict(spa_ok(cli, "therapist-update", "TH-01", "--qualifications", "facial"))[
        "qualifications"
    ] == ["facial"]
    assert (
        as_dict(spa_ok(cli, "therapist-update", "TH-01", "--status", "leave"))["status"] == "leave"
    )
    assert (
        as_dict(spa_ok(cli, "therapist-update", "TH-01", "--status", "active"))["status"]
        == "active"
    )
    assert [
        r["code"] for r in as_list(spa_ok(cli, "therapist-list", "--qualification", "facial"))
    ] == ["TH-01"]
    assert as_list(spa_ok(cli, "therapist-list", "--qualification", "massage")) == []


def test_shift_windows_overlap_and_touching(spa_cli: Cli) -> None:
    assert (
        as_dict(as_list(spa_ok(spa_cli, "shift-list", "--therapist", "TH-01"))[0])["minutes"] == 480
    )
    shift_refused(spa_cli, "shift_overlap", "SH-02")
    touching = as_dict(
        seed_shift(spa_cli, "SH-02", starts_at=f"{DAY}T16:00", ends_at=f"{DAY}T20:00")
    )
    assert touching["minutes"] == 240
    shift_refused(
        spa_cli,
        "invalid_interval",
        "SH-03",
        exit_code=2,
        starts_at="2026-01-11T08:00",
        ends_at="2026-01-12T01:00",
    )


def test_pool_open_is_earned_by_water_check(cli: Cli) -> None:
    seed_room(cli, "POOL-01", name="Thermal Pool", zone="wet", kind="pool", capacity="20")
    flag_error(
        cli, "pool_water_check_missing", "room-update", "POOL-01", status="open", at=f"{DAY}T07:00"
    )
    check = as_dict(water_check(cli, chlorine="31"))
    assert (check["in_range"], check["chlorine_status"], check["pool_closed"]) == (
        False,
        "high",
        False,
    )
    flag_error(
        cli, "pool_water_out_of_range", "room-update", "POOL-01", status="open", at=f"{DAY}T07:30"
    )
    good = as_dict(
        water_check(cli, chlorine="30", ph="72", at=f"{DAY}T08:00", temperature_x10="285")
    )
    assert (good["in_range"], good["chlorine_status"], good["ph_status"]) == (True, "ok", "ok")
    opened = as_dict(
        spa_ok(cli, "room-update", "POOL-01", "--status", "open", "--at", f"{DAY}T08:05")
    )
    assert (opened["status"], opened["latest_chlorine_x10"]) == ("open", 30)
    bad = as_dict(water_check(cli, ph="79", at=f"{DAY}T12:00"))
    assert (bad["in_range"], bad["ph_status"], bad["pool_closed"], bad["room_status"]) == (
        False,
        "high",
        True,
        "closed",
    )
    out = as_list(spa_answer(cli, 1, "water-check-list", "--out-of-range-only"))
    assert [row["chlorine_x10"] for row in out] == [31, 20]
    open_room(cli, "RM-09")
    flag_error(
        cli, "room_not_pool", "water-check-add", room="RM-09", chlorine_x10="20", ph_x10="74"
    )
