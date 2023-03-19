"""Loyalty reports: statement, summary, tier, liability, expiry."""

from __future__ import annotations

from conftest import Cli
from loyalty_support import (
    as_dict,
    as_list,
    earn_points,
    loyalty_answer,
    loyalty_error,
    loyalty_ok,
    seed_campaign,
    seed_member_account,
    seed_programme,
    seed_reward,
)


def _seed_activity(cli: Cli) -> None:
    """ANA: 600 earned, 300 redeemed, 100 short lot expiring."""
    seed_programme(cli)
    seed_reward(cli)
    seed_campaign(cli, source="dining")
    earn_points(cli, "EARN-01", "500", "2026-01-10", expiry_months="24")
    earn_points(cli, "EARN-02", "100", "2026-01-11", expiry_months="1")
    loyalty_ok(
        cli, "redeem-add", "RED-01", "--member", "ANA", "--reward", "DAY-PASS",
        "--redeemed-on", "2026-02-01",
    )


def test_statement_reconciles_opening_to_closing(cli: Cli) -> None:
    _seed_activity(cli)
    statement = as_dict(
        loyalty_ok(
            cli, "statement", "ANA", "--from-on", "2026-01-01", "--to-on", "2026-03-01"
        )
    )
    assert statement["opening_balance_points"] == 0
    assert statement["earned_points"] == 600
    assert statement["redeemed_points"] == 300
    # FIFO took the short lot first, so nothing expired unused:
    # EARN-02 (100, expires 10 Feb) plus 200 of EARN-01.
    assert statement["expired_points"] == 0
    assert statement["closing_balance_points"] == 300
    entries = as_list(statement["entries"])
    assert [(e["kind"], e["code"], e["points_delta"]) for e in entries] == [
        ("earn", "EARN-01", 500),
        ("earn", "EARN-02", 100),
        ("redemption", "RED-01", -300),
    ]
    assert [e["balance_after_points"] for e in entries] == [500, 600, 300]
    assert statement["tier_code"] == "SILVER"
    assert statement["rolling_points"] == 600


def test_statement_expiry_and_void_entries(cli: Cli) -> None:
    seed_programme(cli)
    earn_points(cli, "EARN-01", "100", "2026-01-10", expiry_months="1")
    earn_points(cli, "EARN-02", "50", "2026-01-12")
    loyalty_ok(cli, "earn-void", "EARN-02", "--reason", "till error")
    statement = as_dict(
        loyalty_ok(
            cli, "statement", "ANA", "--from-on", "2026-02-01", "--to-on", "2026-03-01"
        )
    )
    assert statement["opening_balance_points"] == 100
    assert statement["expired_points"] == 100
    assert statement["closing_balance_points"] == 0
    entries = as_list(statement["entries"])
    assert [(e["kind"], e["points_delta"], e["balance_after_points"]) for e in entries] == [
        ("expiry", -100, 0)
    ]
    loyalty_error(
        cli, "invalid_interval", "statement", "ANA",
        "--from-on", "2026-03-01", "--to-on", "2026-02-01", exit_code=2,
    )


def test_summary_and_liability_exact(cli: Cli) -> None:
    _seed_activity(cli)
    seed_member_account(cli, "BOB", name="Bob Rey", email="bob@example.com")
    earn_points(cli, "EARN-03", "50", "2026-01-20", member="BOB")
    summary = as_dict(loyalty_answer(cli, 0, "summary", "--as-of", "2026-02-01"))
    assert summary["members_total"] == 2
    assert summary["members_by_status"] == {"active": 2, "suspended": 0, "closed": 0}
    assert summary["members_by_tier"] == {"BASE": 1, "SILVER": 1}
    assert summary["tiers_active"] == 3
    assert summary["rewards_active"] == 1
    assert summary["campaigns_live"] == 0
    assert summary["points_outstanding"] == 350
    assert summary["lifetime_earned_points"] == 650
    assert summary["lifetime_redeemed_points"] == 300
    assert summary["liability_cents"] == 350
    assert summary["attention"] == 0
    liability = as_dict(
        loyalty_answer(
            cli, 0, "liability", "--as-of", "2026-02-01", "--point-value-cents", "3"
        )
    )
    assert liability["points_outstanding"] == 350
    assert liability["liability_cents"] == 1050
    assert liability["redeemed_points"] == 300
    assert liability["redeemed_value_cents"] == 8000
    by_tier = {row["tier_code"]: row for row in as_list(liability["by_tier"])}
    assert by_tier["SILVER"]["points_outstanding"] == 300
    assert by_tier["SILVER"]["liability_cents"] == 900
    assert by_tier["BASE"]["liability_cents"] == 150


def test_problem_reports_exit_1(cli: Cli) -> None:
    seed_programme(cli)
    earn_points(cli, "EARN-01", "600", "2026-01-10", expiry_months="13")
    # Expiring inside the warning window on 20 Jan 2027 (lot
    # expires 9 Feb 2027) and projected to downgrade by April.
    summary = as_dict(loyalty_answer(cli, 1, "summary", "--as-of", "2027-01-20"))
    assert summary["expiring_soon_points"] == 600
    assert summary["attention"] == 1
    liability = as_dict(loyalty_answer(cli, 1, "liability", "--as-of", "2027-01-20"))
    assert liability["liability_cents"] == 600
    assert liability["attention"] == 1
    # On 5 January the earn is still inside the rolling window,
    # so ANA holds SILVER with a projected downgrade to BASE.
    tiers = as_dict(loyalty_answer(cli, 1, "tier-report", "--as-of", "2027-01-05"))
    assert tiers["attention"] == 1
    risk = as_list(tiers["downgrade_risk"])
    assert risk[0]["member_code"] == "ANA"
    assert risk[0]["tier_code"] == "SILVER"
    assert risk[0]["projected_tier_code"] == "BASE"
    rows = {row["tier_code"]: row for row in as_list(tiers["tiers"])}
    assert rows["SILVER"]["members_count"] == 1
    assert rows["SILVER"]["rolling_points_total"] == 600
    assert rows["GOLD"]["members_count"] == 0
    expiry = as_dict(
        loyalty_answer(
            cli, 1, "expiry-report", "--as-of", "2027-01-20", "--within-days", "30"
        )
    )
    assert expiry["points_expiring"] == 600
    assert expiry["lots_count"] == 1
    lots = as_list(expiry["lots"])
    assert lots[0]["earn_code"] == "EARN-01"
    assert lots[0]["days_to_expiry"] == 20
    quiet = as_dict(
        loyalty_answer(
            cli, 0, "expiry-report", "--as-of", "2026-06-01", "--within-days", "30"
        )
    )
    assert quiet["lots"] == []
    assert quiet["attention"] == 0


def test_suspended_balance_attention(cli: Cli) -> None:
    seed_programme(cli)
    earn_points(cli, "EARN-01", "100", "2026-01-10")
    loyalty_ok(
        cli, "member-update", "ANA", "--status", "suspended", "--reason", "fraud check"
    )
    summary = as_dict(loyalty_answer(cli, 1, "summary", "--as-of", "2026-02-01"))
    assert summary["suspended_balance_points"] == 100
    assert summary["points_outstanding"] == 100
    assert summary["attention"] == 1
