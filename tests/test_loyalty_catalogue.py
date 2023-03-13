"""Loyalty rewards and campaigns: catalogue exactness."""

from __future__ import annotations

from conftest import Cli
from loyalty_support import (
    as_dict,
    as_list,
    campaign_refused,
    loyalty_error,
    loyalty_ok,
    loyalty_validation_error,
    reward_refused,
    seed_campaign,
    seed_reward,
    seed_tiers,
)


def test_reward_exact_value_and_gate_snapshot(cli: Cli) -> None:
    seed_tiers(cli)
    reward = as_dict(seed_reward(cli, min_tier="SILVER"))
    assert reward["points_cost"] == 300
    assert reward["value_cents"] == 8000
    assert reward["cents_per_point_x100"] == 2667
    assert reward["min_tier_code"] == "SILVER"
    assert reward["min_threshold_points"] == 500
    # Retuning the tier does not re-gate the catalogued reward.
    loyalty_ok(cli, "tier-update", "SILVER", "--threshold-points", "450")
    rows = as_list(loyalty_ok(cli, "reward-list", "--kind", "lift_ticket"))
    assert rows[0]["min_threshold_points"] == 500
    updated = as_dict(
        loyalty_ok(
            cli, "reward-update", "DAY-PASS", "--points-cost", "250",
            "--value-cents", "7500",
        )
    )
    assert updated["cents_per_point_x100"] == 3000
    cleared = as_dict(loyalty_ok(cli, "reward-update", "DAY-PASS", "--clear-min-tier"))
    assert cleared["min_tier_code"] is None
    assert cleared["min_threshold_points"] == 0


def test_reward_refusals_and_retire(cli: Cli) -> None:
    seed_tiers(cli)
    seed_reward(cli)
    reward_refused(cli, "duplicate_loyalty_reward_code", "DAY-PASS")
    reward_refused(cli, "out_of_range", "FREE", points_cost="0", exit_code=2)
    reward_refused(cli, "invalid_choice", "ODD", kind="helicopter", exit_code=2)
    reward_refused(cli, "loyalty_tier_not_found", "GATED", min_tier="NOPE")
    loyalty_ok(
        cli, "tier-update", "GOLD", "--status", "retired", "--reason", "merged into silver"
    )
    reward_refused(cli, "loyalty_tier_retired", "GATED", min_tier="GOLD")
    loyalty_validation_error(
        cli, "reason_required", "reward-update", "DAY-PASS", "--status", "retired"
    )
    retired = as_dict(
        loyalty_ok(
            cli, "reward-update", "DAY-PASS", "--status", "retired", "--reason", "season over"
        )
    )
    assert retired["status"] == "retired"
    loyalty_error(
        cli, "invalid_state_transition", "reward-update", "DAY-PASS", "--status", "active"
    )


def test_campaign_window_exactness(cli: Cli) -> None:
    campaign = as_dict(seed_campaign(cli, source="dining"))
    assert campaign["window_days"] == 31
    assert campaign["source_kind"] == "dining"
    assert campaign["earns_count"] == 0
    campaign_refused(cli, "duplicate_loyalty_campaign_code", "DOUBLE-JAN")
    campaign_refused(cli, "invalid_interval", "BACKWARD", ends_on="2025-12-31", exit_code=2)
    campaign_refused(
        cli, "campaign_window_too_long", "FOREVER", ends_on="2027-01-02", exit_code=2
    )
    campaign_refused(cli, "invalid_choice", "ODD", source="helicopter", exit_code=2)
    moved = as_dict(
        loyalty_ok(
            cli, "campaign-update", "DOUBLE-JAN", "--ends-on", "2026-02-15", "--clear-source"
        )
    )
    assert moved["window_days"] == 46
    assert moved["source_kind"] is None
    rows = as_list(
        loyalty_ok(cli, "campaign-list", "--from-on", "2026-01-01", "--to-on", "2026-01-31")
    )
    assert [row["code"] for row in rows] == ["DOUBLE-JAN"]


def test_campaign_cancel_terminal(cli: Cli) -> None:
    seed_campaign(cli)
    loyalty_validation_error(
        cli, "reason_required", "campaign-update", "DOUBLE-JAN", "--status", "cancelled"
    )
    cancelled = as_dict(
        loyalty_ok(
            cli,
            "campaign-update",
            "DOUBLE-JAN",
            "--status",
            "cancelled",
            "--reason",
            "budget pulled",
        )
    )
    assert cancelled["status"] == "cancelled"
    assert cancelled["status_reason"] == "budget pulled"
    loyalty_error(
        cli,
        "invalid_state_transition",
        "campaign-update",
        "DOUBLE-JAN",
        "--status",
        "active",
    )
    loyalty_error(cli, "loyalty_campaign_not_found", "campaign-update", "NOPE", "--name", "Nope")
