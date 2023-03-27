"""Loyalty edges: retiring tiers, campaign bounds, re-redemption."""

from __future__ import annotations

from conftest import Cli
from loyalty_support import (
    as_dict,
    as_list,
    earn_points,
    loyalty_ok,
    seed_campaign,
    seed_earn,
    seed_programme,
    seed_redemption,
    seed_reward,
    show_member,
)


def test_retiring_held_tier_falls_to_next_rung(cli: Cli) -> None:
    seed_programme(cli)
    earn_points(cli, "EARN-01", "600", "2026-01-10")
    assert show_member(cli, as_of="2026-01-10")["tier_code"] == "SILVER"
    loyalty_ok(cli, "tier-update", "SILVER", "--status", "retired", "--reason", "merged")
    view = show_member(cli, as_of="2026-01-10")
    assert view["tier_code"] == "BASE"
    assert view["benefits"] == ["early_lifts"]
    assert view["next_tier_code"] == "GOLD"
    assert view["points_to_next_tier"] == 1400
    assert view["balance_points"] == 600


def test_campaign_window_bounds_inclusive(cli: Cli) -> None:
    seed_programme(cli)
    seed_campaign(cli, source="dining", starts_on="2026-01-10", ends_on="2026-01-20")
    earns = [
        as_dict(seed_earn(cli, "EARN-01", spend_cents="10000", earned_on="2026-01-09")),
        as_dict(seed_earn(cli, "EARN-02", spend_cents="10000", earned_on="2026-01-10")),
        as_dict(seed_earn(cli, "EARN-03", spend_cents="10000", earned_on="2026-01-20")),
        as_dict(seed_earn(cli, "EARN-04", spend_cents="10000", earned_on="2026-01-21")),
    ]
    assert [earn["campaign_code"] for earn in earns] == [
        None,
        "DOUBLE-JAN",
        "DOUBLE-JAN",
        None,
    ]
    # The fourth earn posts at SILVER 1.25x: rolling hit 500.
    assert [earn["points"] for earn in earns] == [100, 200, 200, 125]
    assert earns[3]["tier_code"] == "SILVER"


def test_cancelled_campaign_never_applies_backdated(cli: Cli) -> None:
    seed_programme(cli)
    seed_campaign(cli, source="dining")
    loyalty_ok(
        cli,
        "campaign-update",
        "DOUBLE-JAN",
        "--status",
        "cancelled",
        "--reason",
        "budget pulled",
    )
    earn = as_dict(seed_earn(cli, spend_cents="10000", earned_on="2026-01-10"))
    assert earn["campaign_code"] is None
    assert earn["campaign_multiplier_bps"] == 10000
    assert earn["points"] == 100


def test_redeem_again_after_cancellation_same_fifo(cli: Cli) -> None:
    seed_programme(cli)
    seed_reward(cli)
    earn_points(cli, "EARN-01", "200", "2026-01-10", expiry_months="1")
    earn_points(cli, "EARN-02", "200", "2026-01-11", expiry_months="24")
    first = as_dict(seed_redemption(cli))
    loyalty_ok(cli, "redeem-cancel", "RED-01", "--reason", "guest changed mind")
    second = as_dict(seed_redemption(cli, "RED-02"))
    assert second["allocations"] == first["allocations"]
    assert second["balance_after_points"] == 100
    rows = as_list(loyalty_ok(cli, "redeem-list", "--member", "ANA"))
    assert [(row["code"], row["status"]) for row in rows] == [
        ("RED-01", "cancelled"),
        ("RED-02", "completed"),
    ]


def test_statement_shows_void_and_cancel_at_zero(cli: Cli) -> None:
    seed_programme(cli)
    seed_reward(cli, points_cost="100")
    earn_points(cli, "EARN-01", "200", "2026-01-10")
    earn_points(cli, "EARN-02", "50", "2026-01-11")
    loyalty_ok(cli, "earn-void", "EARN-02", "--reason", "till error")
    loyalty_ok(
        cli,
        "redeem-add",
        "RED-01",
        "--member",
        "ANA",
        "--reward",
        "DAY-PASS",
        "--redeemed-on",
        "2026-02-01",
    )
    loyalty_ok(cli, "redeem-cancel", "RED-01", "--reason", "guest changed mind")
    statement = as_dict(
        loyalty_ok(cli, "statement", "ANA", "--from-on", "2026-01-01", "--to-on", "2026-03-01")
    )
    assert statement["voided_points"] == 50
    assert statement["redeemed_points"] == 0
    assert statement["closing_balance_points"] == 200
    entries = as_list(statement["entries"])
    assert [(e["kind"], e["code"], e["points_delta"]) for e in entries] == [
        ("earn", "EARN-01", 200),
        ("earn", "EARN-02", 0),
        ("redemption", "RED-01", 0),
    ]
