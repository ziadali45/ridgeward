"""Banquet spaces, packages, coordinators: exact catalog rules."""

from __future__ import annotations

from banquet_support import (
    as_dict,
    as_list,
    banquet_error,
    banquet_ok,
    banquet_validation_error,
    flag_error,
    seed_booking,
    seed_coordinator,
)
from conftest import Cli, seed_member


def test_space_capacities_by_layout_and_status_flow(banquet_cli: Cli) -> None:
    spaces = as_list(banquet_ok(banquet_cli, "space-list"))
    assert len(spaces) == 1
    hall = as_dict(spaces[0])
    assert hall["status"] == "open"
    assert hall["capacities"] == {
        "seated": 200,
        "standing": 300,
        "theatre": 250,
        "cabaret": 160,
    }
    assert hall["rental_cents"] == 250000
    # Layout filter: cabaret holds 160, so a 161 floor excludes it.
    assert as_list(banquet_ok(banquet_cli, "space-list", "--layout", "cabaret")) != []
    assert (
        as_list(
            banquet_ok(banquet_cli, "space-list", "--layout", "cabaret", "--min-capacity", "161")
        )
        == []
    )
    assert (
        len(
            as_list(
                banquet_ok(
                    banquet_cli, "space-list", "--layout", "standing", "--min-capacity", "300"
                )
            )
        )
        == 1
    )
    # Maintenance returns through closed; retiring is terminal.
    maintained = as_dict(
        banquet_ok(
            banquet_cli,
            "space-update",
            "HALL-01",
            "--status",
            "maintenance",
            "--reason",
            "roof work",
        )
    )
    assert maintained["status"] == "maintenance"
    banquet_error(
        banquet_cli,
        "invalid_state_transition",
        "space-update",
        "HALL-01",
        "--status",
        "open",
    )
    closed = as_dict(
        banquet_ok(
            banquet_cli,
            "space-update",
            "HALL-01",
            "--status",
            "closed",
            "--reason",
            "works done",
        )
    )
    assert closed["status_reason"] == "works done"
    reopened = as_dict(banquet_ok(banquet_cli, "space-update", "HALL-01", "--status", "open"))
    assert reopened["status"] == "open"


def test_coordinator_member_link_and_status(banquet_cli: Cli) -> None:
    seed_member(banquet_cli, "M-02", certs=())
    second = as_dict(seed_coordinator(banquet_cli, "CO-02", member="M-02", specialties="corporate"))
    assert second["member_code"] == "M-02"
    leave = as_dict(banquet_ok(banquet_cli, "coordinator-update", "CO-02", "--status", "leave"))
    assert leave["status"] == "leave"
    back = as_dict(banquet_ok(banquet_cli, "coordinator-update", "CO-02", "--status", "active"))
    assert back["status"] == "active"
    banquet_ok(banquet_cli, "coordinator-update", "CO-02", "--status", "retired")
    banquet_error(
        banquet_cli,
        "invalid_state_transition",
        "coordinator-update",
        "CO-02",
        "--status",
        "active",
    )
    banquet_validation_error(
        banquet_cli,
        "invalid_choice",
        "coordinator-add",
        "CO-03",
        "--member",
        "M-02",
        "--specialties",
        "weddings,pyrotechnics",
    )


def test_space_refusals(banquet_cli: Cli) -> None:
    flag_error(
        banquet_cli,
        "duplicate_space_code",
        "space-add",
        "HALL-01",
        name="Copy",
        kind="barn",
        seated_capacity="10",
        standing_capacity="10",
        theatre_capacity="10",
        cabaret_capacity="10",
        rental_cents="100",
    )
    flag_error(
        banquet_cli,
        "space_capacity_empty",
        "space-add",
        "EMPTY-01",
        name="Empty",
        kind="barn",
        seated_capacity="0",
        standing_capacity="0",
        theatre_capacity="0",
        cabaret_capacity="0",
        rental_cents="100",
        exit_code=2,
    )
    banquet_error(banquet_cli, "space_not_found", "space-update", "NOPE-01", "--name", "X")
    banquet_validation_error(
        banquet_cli, "reason_required", "space-update", "HALL-01", "--status", "closed"
    )
    banquet_validation_error(banquet_cli, "no_changes", "space-update", "HALL-01")
    banquet_validation_error(
        banquet_cli, "no_changes", "space-update", "HALL-01", "--status", "open"
    )


def test_space_capacity_never_shrinks_below_live_bookings(banquet_cli: Cli) -> None:
    seed_booking(banquet_cli)  # 121 seated
    banquet_error(
        banquet_cli,
        "capacity_below_bookings",
        "space-update",
        "HALL-01",
        "--seated-capacity",
        "120",
    )
    shrunk = as_dict(banquet_ok(banquet_cli, "space-update", "HALL-01", "--seated-capacity", "121"))
    assert shrunk["seated_capacity"] == 121
    assert shrunk["live_bookings"] == 1
    assert shrunk["live_guests"] == 121
    # Rental repricing never rewrites the sold booking snapshot.
    banquet_ok(banquet_cli, "space-update", "HALL-01", "--rental-cents", "300000")
    booking = as_dict(banquet_ok(banquet_cli, "booking-show", "BK-01"))
    assert booking["rental_cents"] == 250000


def test_package_rules_and_retirement(banquet_cli: Cli) -> None:
    packages = as_list(banquet_ok(banquet_cli, "package-list", "--inclusion", "bar"))
    assert len(packages) == 1
    package = as_dict(packages[0])
    assert package["per_head_cents"] == 12345
    assert package["minimum_guests"] == 50
    assert package["inclusions"] == ["ceremony", "catering", "bar", "cake"]
    assert as_list(banquet_ok(banquet_cli, "package-list", "--inclusion", "music")) == []
    flag_error(
        banquet_cli,
        "duplicate_package_code",
        "package-add",
        "PKG-01",
        name="Copy",
        kind="gala",
        per_head_cents="100",
        minimum_guests="10",
    )
    banquet_validation_error(
        banquet_cli,
        "invalid_choice",
        "package-add",
        "PKG-02",
        "--name",
        "Bad",
        "--kind",
        "wedding",
        "--per-head-cents",
        "100",
        "--minimum-guests",
        "10",
        "--inclusions",
        "catering,fireworks",
    )
    banquet_validation_error(
        banquet_cli,
        "duplicate_choice",
        "package-add",
        "PKG-02",
        "--name",
        "Bad",
        "--kind",
        "wedding",
        "--per-head-cents",
        "100",
        "--minimum-guests",
        "10",
        "--inclusions",
        "bar,bar",
    )
    updated = as_dict(
        banquet_ok(
            banquet_cli,
            "package-update",
            "PKG-01",
            "--per-head-cents",
            "13000",
            "--inclusions",
            "catering,bar",
        )
    )
    assert updated["per_head_cents"] == 13000
    assert updated["inclusions"] == ["catering", "bar"]
    retired = as_dict(banquet_ok(banquet_cli, "package-update", "PKG-01", "--status", "retired"))
    assert retired["status"] == "retired"
    banquet_error(
        banquet_cli,
        "invalid_state_transition",
        "package-update",
        "PKG-01",
        "--status",
        "active",
    )


def test_coordinator_duplicate_member_refused(banquet_cli: Cli) -> None:
    flag_error(
        banquet_cli,
        "duplicate_coordinator_member",
        "coordinator-add",
        "CO-02",
        member="M-01",
    )
    coordinators = as_list(banquet_ok(banquet_cli, "coordinator-list", "--specialty", "vendors"))
    assert len(coordinators) == 1
    coordinator = as_dict(coordinators[0])
    assert coordinator["member_code"] == "M-01"
    assert coordinator["specialties"] == ["weddings", "vendors", "timeline"]
