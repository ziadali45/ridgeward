"""Loyalty redemptions: FIFO, gates, balance, cancellation."""

from __future__ import annotations

from conftest import Cli
from loyalty_support import (
    as_dict,
    as_list,
    earn_points,
    loyalty_error,
    loyalty_ok,
    loyalty_validation_error,
    redeem_refused,
    seed_programme,
    seed_redemption,
    seed_reward,
    show_member,
)


def _seed_lots(cli: Cli) -> None:
    seed_programme(cli)
    seed_reward(cli)
    earn_points(cli, "EARN-01", "200", "2026-01-10", expiry_months="1")
    earn_points(cli, "EARN-02", "200", "2026-01-11", expiry_months="24")
    earn_points(cli, "EARN-03", "200", "2026-01-12", expiry_months="6")


def test_fifo_earliest_expiry_first(cli: Cli) -> None:
    _seed_lots(cli)
    redemption = as_dict(seed_redemption(cli))
    assert redemption["points_cost"] == 300
    assert redemption["value_cents"] == 8000
    assert redemption["allocations"] == [
        {"earn_code": "EARN-01", "points": 200, "expires_on": "2026-02-09"},
        {"earn_code": "EARN-03", "points": 100, "expires_on": "2026-07-11"},
    ]
    assert redemption["balance_after_points"] == 300
    view = show_member(cli, as_of="2026-02-01")
    assert view["balance_points"] == 300
    assert view["lifetime_redeemed_points"] == 300
    assert view["rolling_points"] == 600
    assert view["tier_code"] == "SILVER"
    lots = as_list(loyalty_ok(cli, "earn-list", "--member", "ANA", "--as-of", "2026-02-01"))
    remaining = {row["code"]: row["remaining_points"] for row in lots}
    assert remaining == {"EARN-01": 0, "EARN-02": 200, "EARN-03": 100}


def test_insufficient_and_expired_balance_refused(cli: Cli) -> None:
    seed_programme(cli)
    seed_reward(cli, points_cost="301")
    earn_points(cli, "EARN-01", "300", "2026-01-10")
    redeem_refused(cli, "insufficient_points", "RED-01")
    seed_reward(cli, "CHEAP", points_cost="100", value_cents="1000")
    earn_points(cli, "EARN-02", "100", "2026-01-10", expiry_months="1")
    # On 15 February the short lot is expired; only 300 remain,
    # so a 301 redemption still refuses whole.
    redeem_refused(cli, "insufficient_points", "RED-02", redeemed_on="2026-02-15")
    ok = as_dict(
        loyalty_ok(
            cli,
            "redeem-add",
            "RED-03",
            "--member",
            "ANA",
            "--reward",
            "CHEAP",
            "--redeemed-on",
            "2026-02-15",
        )
    )
    assert ok["allocations"] == [
        {"earn_code": "EARN-01", "points": 100, "expires_on": "2028-01-09"}
    ]
    assert ok["balance_after_points"] == 200


def test_reward_tier_gate_earned(cli: Cli) -> None:
    seed_programme(cli)
    seed_reward(cli, points_cost="100", min_tier="SILVER")
    earn_points(cli, "EARN-01", "400", "2026-01-10")
    redeem_refused(cli, "reward_tier_required", "RED-01")
    earn_points(cli, "EARN-02", "200", "2026-01-11")
    redemption = as_dict(seed_redemption(cli))
    assert redemption["balance_after_points"] == 500


def test_cancel_restores_lots_and_frees_void(cli: Cli) -> None:
    _seed_lots(cli)
    seed_redemption(cli)
    loyalty_error(cli, "earn_already_redeemed", "earn-void", "EARN-01", "--reason", "error")
    loyalty_validation_error(cli, "reason_required", "redeem-cancel", "RED-01")
    cancelled = as_dict(
        loyalty_ok(cli, "redeem-cancel", "RED-01", "--reason", "guest changed mind")
    )
    assert cancelled["status"] == "cancelled"
    assert show_member(cli, as_of="2026-02-01")["balance_points"] == 600
    loyalty_error(cli, "redemption_not_completed", "redeem-cancel", "RED-01", "--reason", "again")
    voided = as_dict(loyalty_ok(cli, "earn-void", "EARN-01", "--reason", "till error"))
    assert voided["status"] == "voided"
    assert show_member(cli, as_of="2026-02-01")["balance_points"] == 400


def test_redemption_state_refusals_and_close_guard(cli: Cli) -> None:
    seed_programme(cli)
    seed_reward(cli, points_cost="100")
    earn_points(cli, "EARN-01", "100", "2026-01-10")
    loyalty_error(
        cli,
        "member_has_balance",
        "member-update",
        "ANA",
        "--status",
        "closed",
        "--reason",
        "leaving",
        "--as-of",
        "2026-02-01",
    )
    loyalty_ok(cli, "member-update", "ANA", "--status", "suspended", "--reason", "fraud check")
    redeem_refused(cli, "loyalty_member_not_active", "RED-01")
    loyalty_ok(cli, "member-update", "ANA", "--status", "active")
    loyalty_ok(cli, "reward-update", "DAY-PASS", "--status", "retired", "--reason", "season over")
    redeem_refused(cli, "loyalty_reward_retired", "RED-01")
    seed_reward(cli, "SPA-DAY", kind="spa", points_cost="100", value_cents="5000")
    loyalty_ok(
        cli,
        "redeem-add",
        "RED-02",
        "--member",
        "ANA",
        "--reward",
        "SPA-DAY",
        "--redeemed-on",
        "2026-02-01",
    )
    closed = as_dict(
        loyalty_ok(
            cli,
            "member-update",
            "ANA",
            "--status",
            "closed",
            "--reason",
            "leaving",
            "--as-of",
            "2026-02-01",
        )
    )
    assert closed["status"] == "closed"
    assert closed["balance_points"] == 0
