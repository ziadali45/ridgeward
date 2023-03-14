"""Loyalty earns: exact points, campaigns, expiry, voiding."""

from __future__ import annotations

from conftest import Cli
from loyalty_support import (
    as_dict,
    as_list,
    earn_points,
    earn_refused,
    loyalty_error,
    loyalty_ok,
    loyalty_validation_error,
    seed_campaign,
    seed_earn,
    seed_programme,
    show_member,
)


def test_spend_earn_exact_half_up_and_expiry(cli: Cli) -> None:
    seed_programme(cli)
    earn = as_dict(seed_earn(cli))
    assert earn["spend_cents"] == 10050
    assert earn["base_points_x100"] == 10050
    assert earn["tier_code"] == "BASE"
    assert earn["tier_multiplier_bps"] == 10000
    assert earn["campaign_code"] is None
    assert earn["points"] == 101
    assert earn["expires_on"] == "2028-01-09"
    assert earn["remaining_points"] == 101
    view = show_member(cli, as_of="2026-01-10")
    assert view["balance_points"] == 101
    assert view["rolling_points"] == 101
    assert view["points_to_next_tier"] == 399


def test_campaign_best_wins_and_tier_multiplier(cli: Cli) -> None:
    seed_programme(cli)
    seed_campaign(cli, source="dining")
    seed_campaign(cli, "HALF-AGAIN", multiplier_bps="15000")
    first = as_dict(seed_earn(cli))
    assert first["campaign_code"] == "DOUBLE-JAN"
    assert first["campaign_multiplier_bps"] == 20000
    assert first["points"] == 201
    # A goodwill bonus is unscoped-campaign only: 400 * 1.5 = 600.
    bonus = earn_points(cli, "EARN-02", "400", "2026-01-11")
    assert bonus["campaign_code"] == "HALF-AGAIN"
    assert bonus["points"] == 600
    view = show_member(cli, as_of="2026-01-11")
    assert view["rolling_points"] == 801
    assert view["tier_code"] == "SILVER"
    # Next dining earn: 100.50 base * 1.25 tier * 2.0 campaign.
    third = as_dict(seed_earn(cli, "EARN-03", earned_on="2026-01-12"))
    assert third["tier_code"] == "SILVER"
    assert third["tier_multiplier_bps"] == 12500
    assert third["points"] == 251
    rows = as_list(loyalty_ok(cli, "campaign-list"))
    by_code = {row["code"]: row for row in rows}
    assert by_code["DOUBLE-JAN"]["earns_count"] == 2
    assert by_code["DOUBLE-JAN"]["points_posted"] == 452
    assert by_code["HALF-AGAIN"]["points_posted"] == 600


def test_expiry_month_end_clamp(cli: Cli) -> None:
    seed_programme(cli)
    earn = earn_points(cli, "EARN-01", "10", "2026-01-31", expiry_months="1")
    assert earn["expires_on"] == "2026-02-27"
    leap = earn_points(cli, "EARN-02", "10", "2028-01-31", expiry_months="1")
    assert leap["expires_on"] == "2028-02-28"
    listed = as_list(
        loyalty_ok(cli, "earn-list", "--member", "ANA", "--as-of", "2026-02-28")
    )
    by_code = {row["code"]: row for row in listed}
    assert by_code["EARN-01"]["is_expired"] is True
    assert by_code["EARN-01"]["days_to_expiry"] == -1
    view = show_member(cli, as_of="2026-02-28")
    assert view["balance_points"] == 0
    assert view["expired_points"] == 10
    assert view["rolling_points"] == 10


def test_earn_basis_and_state_refusals(cli: Cli) -> None:
    seed_programme(cli)
    earn_refused(cli, "invalid_earn_basis", "E-1", base_points="10", exit_code=2)
    earn_refused(
        cli, "invalid_earn_basis", "E-2", source="referral", exit_code=2
    )
    earn_refused(cli, "out_of_range", "E-3", spend_cents="0", exit_code=2)
    earn_refused(cli, "earn_rounds_to_zero", "E-4", spend_cents="49", exit_code=2)
    half = as_dict(seed_earn(cli, "E-5", spend_cents="50"))
    assert half["points"] == 1
    earn_refused(cli, "earn_before_enrolment", "E-6", earned_on="2025-12-31")
    earn_refused(cli, "loyalty_member_not_found", "E-7", member="NOPE")
    loyalty_ok(
        cli, "member-update", "ANA", "--status", "suspended", "--reason", "fraud check"
    )
    earn_refused(cli, "loyalty_member_not_active", "E-8")


def test_void_earn_drops_balance_and_rolling(cli: Cli) -> None:
    seed_programme(cli)
    earn_points(cli, "EARN-01", "600", "2026-01-10")
    assert show_member(cli, as_of="2026-01-10")["tier_code"] == "SILVER"
    loyalty_validation_error(cli, "reason_required", "earn-void", "EARN-01")
    voided = as_dict(
        loyalty_ok(cli, "earn-void", "EARN-01", "--reason", "till error")
    )
    assert voided["status"] == "voided"
    assert voided["remaining_points"] == 0
    view = show_member(cli, as_of="2026-01-10")
    assert view["balance_points"] == 0
    assert view["rolling_points"] == 0
    assert view["tier_code"] == "BASE"
    loyalty_error(cli, "earn_not_posted", "earn-void", "EARN-01", "--reason", "again")


def test_tier_downgrade_when_window_rolls(cli: Cli) -> None:
    seed_programme(cli)
    earn_points(cli, "EARN-01", "600", "2026-01-10", expiry_months="36")
    held = show_member(cli, as_of="2027-01-09")
    assert held["rolling_points"] == 600
    assert held["tier_code"] == "SILVER"
    assert held["downgrade_risk"] is True
    assert held["projected_tier_code"] == "BASE"
    dropped = show_member(cli, as_of="2027-01-10")
    assert dropped["rolling_points"] == 0
    assert dropped["tier_code"] == "BASE"
    assert dropped["balance_points"] == 600
    assert dropped["points_to_next_tier"] == 500
