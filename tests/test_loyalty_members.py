"""Loyalty members: enrolment, pass link, status, derived view."""

from __future__ import annotations

import pytest

from conftest import Cli, seed_zone
from loyalty_support import (
    as_dict,
    as_list,
    loyalty_error,
    loyalty_ok,
    loyalty_validation_error,
    member_refused,
    seed_member_account,
    seed_programme,
    show_member,
)
from ticketing_support import seed_product, sell_pass


def test_enrol_derived_view_no_tier_set(cli: Cli) -> None:
    seed_programme(cli)
    view = show_member(cli)
    assert view["code"] == "ANA"
    assert view["status"] == "active"
    assert view["pass_code"] is None
    assert view["balance_points"] == 0
    assert view["rolling_points"] == 0
    assert view["tier_code"] == "BASE"
    assert view["next_tier_code"] == "SILVER"
    assert view["points_to_next_tier"] == 500
    assert view["downgrade_risk"] is False
    # Tier is derived, never set: the flag does not exist.
    with pytest.raises(SystemExit) as excinfo:
        cli.run("--json", "loyalty", "member-update", "ANA", "--tier", "GOLD")
    assert excinfo.value.code == 2


def test_enrol_refusals(cli: Cli) -> None:
    seed_programme(cli)
    member_refused(cli, "duplicate_loyalty_member_code", "ANA")
    member_refused(cli, "invalid_email", "BOB", email="not-an-email", exit_code=2)
    loyalty_error(cli, "pass_not_found", "member-add", "BOB", "--name", "Bob", "--pass", "PASS-99")
    loyalty_error(cli, "loyalty_member_not_found", "member-show", "NOPE")


def test_pass_link_earned_and_unique(cli: Cli) -> None:
    seed_programme(cli)
    seed_zone(cli, "LIFT-01", kind="lift")
    seed_product(cli)
    sell_pass(cli)
    sell_pass(cli, "PASS-02")
    linked = as_dict(loyalty_ok(cli, "member-link-pass", "ANA", "--pass", "PASS-01"))
    assert linked["pass_code"] == "PASS-01"
    loyalty_validation_error(cli, "no_changes", "member-link-pass", "ANA", "--pass", "PASS-01")
    seed_member_account(cli, "BOB", name="Bob Rey", email="bob@example.com")
    loyalty_error(cli, "pass_already_linked", "member-link-pass", "BOB", "--pass", "PASS-01")
    loyalty_validation_error(
        cli, "invalid_pass_link", "member-link-pass", "ANA", "--pass", "PASS-02", "--clear"
    )
    relinked = as_dict(loyalty_ok(cli, "member-link-pass", "ANA", "--pass", "PASS-02"))
    assert relinked["pass_code"] == "PASS-02"
    cleared = as_dict(loyalty_ok(cli, "member-link-pass", "ANA", "--clear"))
    assert cleared["pass_code"] is None
    # Enrolment may link directly once the pass is free again.
    cara = seed_member_account(
        cli, "CARA", name="Cara Rey", email="cara@example.com", **{"pass": "PASS-01"}
    )
    assert as_dict(cara)["pass_code"] == "PASS-01"


def test_member_status_lifecycle(cli: Cli) -> None:
    seed_programme(cli)
    loyalty_validation_error(
        cli, "reason_required", "member-update", "ANA", "--status", "suspended"
    )
    suspended = as_dict(
        loyalty_ok(
            cli, "member-update", "ANA", "--status", "suspended", "--reason", "fraud check"
        )
    )
    assert suspended["status"] == "suspended"
    assert suspended["status_reason"] == "fraud check"
    back = as_dict(loyalty_ok(cli, "member-update", "ANA", "--status", "active"))
    assert back["status"] == "active"
    closed = as_dict(
        loyalty_ok(
            cli,
            "member-update",
            "ANA",
            "--status",
            "closed",
            "--reason",
            "moved away",
            "--as-of",
            "2026-02-01",
        )
    )
    assert closed["status"] == "closed"
    loyalty_error(
        cli, "invalid_state_transition", "member-update", "ANA", "--status", "active"
    )
    rows = as_list(loyalty_ok(cli, "member-list", "--status", "closed", "--as-of", "2026-02-01"))
    assert [row["code"] for row in rows] == ["ANA"]
    silver = loyalty_ok(cli, "member-list", "--tier", "SILVER", "--as-of", "2026-02-01")
    assert as_list(silver) == []
    base = as_list(loyalty_ok(cli, "member-list", "--tier", "BASE", "--as-of", "2026-02-01"))
    assert [row["code"] for row in base] == ["ANA"]
