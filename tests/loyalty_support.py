"""Shared seed builders for the loyalty test suites.

The base programme has three tiers -- BASE at 0 points and
1.0x, SILVER at 500 points and 1.25x, GOLD at 2,000 points
and 1.5x -- and member ANA enrolled 1 January 2026. Spends
are chosen so multiplier arithmetic lands on exact,
checkable points: 10,050 cents is 100.50 base points.
"""

from __future__ import annotations

from cli_support import validation_error
from conftest import Cli, area_helpers, as_dict, coded_seed, flags

ENROLLED = "2026-01-01"
__all__ = ["ENROLLED"]

seed_tier = coded_seed(
    "loyalty",
    "tier-add",
    "BASE",
    name="Tier {code}",
    threshold_points="0",
    earn_multiplier_bps="10000",
)
seed_member_account = coded_seed(
    "loyalty",
    "member-add",
    "ANA",
    name="Ana Rey",
    email="ana@example.com",
    enrolled_on=ENROLLED,
)
seed_reward = coded_seed(
    "loyalty",
    "reward-add",
    "DAY-PASS",
    name="Reward {code}",
    kind="lift_ticket",
    points_cost="300",
    value_cents="8000",
)
seed_campaign = coded_seed(
    "loyalty",
    "campaign-add",
    "DOUBLE-JAN",
    name="Campaign {code}",
    multiplier_bps="20000",
    starts_on="2026-01-01",
    ends_on="2026-01-31",
)
seed_earn = coded_seed(
    "loyalty",
    "earn-add",
    "EARN-01",
    member="ANA",
    source="dining",
    spend_cents="10050",
    earned_on="2026-01-10",
)
seed_redemption = coded_seed(
    "loyalty",
    "redeem-add",
    "RED-01",
    member="ANA",
    reward="DAY-PASS",
    redeemed_on="2026-02-01",
)

loyalty_ok, loyalty_error, loyalty_answer, _ = area_helpers("loyalty")
loyalty_validation_error = validation_error(loyalty_error)


def seed_tiers(cli: Cli) -> None:
    """BASE 0/1.0x, SILVER 500/1.25x with lounge, GOLD 2000/1.5x."""
    seed_tier(cli, benefits="early_lifts")
    seed_tier(
        cli,
        "SILVER",
        threshold_points="500",
        earn_multiplier_bps="12500",
        benefits="lounge_access,guest_pass",
    )
    seed_tier(
        cli,
        "GOLD",
        threshold_points="2000",
        earn_multiplier_bps="15000",
        benefits="priority_booking,free_rental,lounge_access",
    )


def seed_programme(cli: Cli) -> None:
    """Three tiers and active member ANA, no points yet."""
    seed_tiers(cli)
    seed_member_account(cli)


def earn_points(
    cli: Cli, code: str, base_points: str, earned_on: str, **extra: str
) -> dict[str, object]:
    """A goodwill bonus earn of exact base points for ANA."""
    values: dict[str, str | bool | None] = {
        "member": "ANA",
        "source": "goodwill",
        "base_points": base_points,
        "earned_on": earned_on,
    }
    values.update(extra)
    return as_dict(loyalty_ok(cli, "earn-add", code, *flags(**values)))


def show_member(cli: Cli, code: str = "ANA", as_of: str = "2026-02-01") -> dict[str, object]:
    return as_dict(loyalty_ok(cli, "member-show", code, "--as-of", as_of))


def refused(leaf: str, defaults: dict[str, str]):  # type: ignore[no-untyped-def]
    """A refused-leaf helper stating only what differs from a seed."""

    def refuse(cli: Cli, expected: str, code: str, exit_code: int = 1, **kw: str) -> None:
        loyalty_error(cli, expected, leaf, code, *flags(**{**defaults, **kw}), exit_code=exit_code)

    return refuse


tier_refused = refused(
    "tier-add", {"name": "Bad", "threshold_points": "10", "earn_multiplier_bps": "10000"}
)
member_refused = refused("member-add", {"name": "Ana Rey", "enrolled_on": ENROLLED})
reward_refused = refused(
    "reward-add",
    {"name": "Bad", "kind": "rental", "points_cost": "100", "value_cents": "1000"},
)
campaign_refused = refused(
    "campaign-add",
    {
        "name": "Bad",
        "multiplier_bps": "20000",
        "starts_on": "2026-01-01",
        "ends_on": "2026-01-31",
    },
)
earn_refused = refused(
    "earn-add",
    {"member": "ANA", "source": "dining", "spend_cents": "10050", "earned_on": "2026-01-10"},
)
redeem_refused = refused(
    "redeem-add", {"member": "ANA", "reward": "DAY-PASS", "redeemed_on": "2026-02-01"}
)


def seed_redeemed_account(cli: Cli) -> dict[str, object]:
    """Programme, 100-point reward, 100 earned, 100 redeemed."""
    seed_programme(cli)
    seed_reward(cli, points_cost="100")
    earn_points(cli, "EARN-01", "100", "2026-01-10")
    return as_dict(seed_redemption(cli))


def close_member(
    cli: Cli, reason: str = "moved away", as_of: str = "2026-02-01"
) -> dict[str, object]:
    """Close ANA's account on a stated date, balance checked."""
    return as_dict(
        loyalty_ok(
            cli,
            "member-update",
            "ANA",
            "--status",
            "closed",
            "--reason",
            reason,
            "--as-of",
            as_of,
        )
    )


def cancel_campaign(cli: Cli, code: str = "DOUBLE-JAN") -> object:
    """Cancel a campaign with the shared budget reason."""
    return loyalty_ok(
        cli, "campaign-update", code, "--status", "cancelled", "--reason", "budget pulled"
    )
