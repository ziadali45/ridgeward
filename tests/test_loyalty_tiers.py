"""Loyalty tiers: thresholds, multipliers, benefits, retiring.

Thresholds are exact points; multipliers exact basis points.
"""

from __future__ import annotations

from conftest import Cli
from loyalty_support import (
    as_dict,
    as_list,
    loyalty_error,
    loyalty_ok,
    loyalty_validation_error,
    seed_tier,
    seed_tiers,
    tier_refused,
)


def test_tier_register_exact_fields(cli: Cli) -> None:
    seed_tiers(cli)
    rows = as_list(loyalty_ok(cli, "tier-list", "--as-of", "2026-02-01"))
    assert [(row["code"], row["threshold_points"], row["earn_multiplier_bps"]) for row in rows] == [
        ("BASE", 0, 10000),
        ("SILVER", 500, 12500),
        ("GOLD", 2000, 15000),
    ]
    assert rows[1]["benefits"] == ["guest_pass", "lounge_access"]
    assert rows[2]["benefits"] == ["priority_booking", "free_rental", "lounge_access"]
    assert [row["members_count"] for row in rows] == [0, 0, 0]
    assert [row["gated_rewards"] for row in rows] == [0, 0, 0]


def test_tier_threshold_uniqueness_and_bounds(cli: Cli) -> None:
    seed_tier(cli)
    tier_refused(cli, "tier_threshold_taken", "OTHER", threshold_points="0")
    tier_refused(cli, "duplicate_loyalty_tier_code", "BASE", threshold_points="9")
    tier_refused(cli, "out_of_range", "NEG", threshold_points="-1", exit_code=2)
    tier_refused(cli, "out_of_range", "LOW", earn_multiplier_bps="999", exit_code=2)
    tier_refused(cli, "out_of_range", "HIGH", earn_multiplier_bps="50001", exit_code=2)
    tier_refused(cli, "invalid_choice", "ODD", benefits="sauna", exit_code=2)
    tier_refused(cli, "duplicate_choice", "TWICE", benefits="guest_pass,guest_pass", exit_code=2)


def test_tier_update_and_retire_terminal(cli: Cli) -> None:
    seed_tiers(cli)
    updated = as_dict(
        loyalty_ok(
            cli,
            "tier-update",
            "SILVER",
            "--threshold-points",
            "450",
            "--earn-multiplier-bps",
            "13000",
            "--benefits",
            "retail_discount",
        )
    )
    assert updated["threshold_points"] == 450
    assert updated["earn_multiplier_bps"] == 13000
    assert updated["benefits"] == ["retail_discount"]
    loyalty_error(cli, "tier_threshold_taken", "tier-update", "GOLD", "--threshold-points", "450")
    loyalty_validation_error(cli, "no_changes", "tier-update", "GOLD")
    loyalty_validation_error(cli, "reason_required", "tier-update", "GOLD", "--status", "retired")
    retired = as_dict(
        loyalty_ok(cli, "tier-update", "GOLD", "--status", "retired", "--reason", "merged")
    )
    assert retired["status"] == "retired"
    assert retired["status_reason"] == "merged"
    loyalty_error(
        cli,
        "invalid_state_transition",
        "tier-update",
        "GOLD",
        "--status",
        "active",
        "--reason",
        "back",
    )
    # A retired threshold frees for a new active rung.
    seed_tier(cli, "PLATINUM", threshold_points="2000", earn_multiplier_bps="17500")
    active = as_list(loyalty_ok(cli, "tier-list", "--status", "active", "--as-of", "2026-02-01"))
    assert [row["code"] for row in active] == ["BASE", "SILVER", "PLATINUM"]


def test_tier_not_found_and_search(cli: Cli) -> None:
    seed_tiers(cli)
    loyalty_error(cli, "loyalty_tier_not_found", "tier-update", "NOPE", "--name", "Nope")
    found = as_list(loyalty_ok(cli, "tier-list", "--search", "silv", "--as-of", "2026-02-01"))
    assert [row["code"] for row in found] == ["SILVER"]
