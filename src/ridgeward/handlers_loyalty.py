"""Handlers for loyalty and membership programme commands.

Declared as data through the shared handler factories; only
the composed member detail and statement views stay explicit.
Problem reports answer negative: a summary with points about
to expire or a suspended balance, a tier report with members
projected to downgrade, a liability report with expiring or
suspended points, and an expiry report that found lots all
exit 1.
"""

from __future__ import annotations

from ridgeward import handlers_common as hc
from ridgeward import (
    loyalty_campaigns,
    loyalty_earns,
    loyalty_members,
    loyalty_redemptions,
    loyalty_reports,
    loyalty_rewards,
    loyalty_tiers,
)

cmd_tier_add = hc.write(
    loyalty_tiers.create_tier,
    fields=(
        "code name threshold_points earn_multiplier_bps",
        ("benefits", "benefits", hc.split_csv),
        hc.NOTES,
    ),
)
cmd_tier_list = hc.read(loyalty_tiers.list_tiers, fields=("status search as_of",))
cmd_tier_update = hc.write(
    loyalty_tiers.update_tier,
    positional="code",
    fields=(
        "name threshold_points earn_multiplier_bps status reason notes",
        (
            "benefits",
            "benefits",
            lambda value: hc.split_csv(value) if isinstance(value, str) else None,
        ),
    ),
)

cmd_member_add = hc.write(
    loyalty_members.create_member,
    fields=(
        "code name",
        ("email", "email", hc.text_or_blank),
        ("pass_code", "pass"),
        "enrolled_on",
        hc.NOTES,
    ),
)
cmd_member_list = hc.read(
    loyalty_members.list_members,
    fields=("status search", ("tier_code", "tier"), "as_of"),
)
cmd_member_show = hc.read(
    loyalty_members.member_view, positional="code", fields=("as_of",)
)
cmd_member_update = hc.write(
    loyalty_members.update_member,
    positional="code",
    fields=("name email status reason as_of notes",),
)
cmd_member_link_pass = hc.write(
    loyalty_members.link_pass,
    positional="code",
    fields=(("pass_code", "pass"), "clear"),
)

cmd_reward_add = hc.write(
    loyalty_rewards.create_reward,
    fields=(
        "code name kind points_cost value_cents",
        ("min_tier_code", "min_tier"),
        hc.NOTES,
    ),
)
cmd_reward_list = hc.read(loyalty_rewards.list_rewards, fields=("kind status search",))
cmd_reward_update = hc.write(
    loyalty_rewards.update_reward,
    positional="code",
    fields=(
        "name points_cost value_cents",
        ("min_tier_code", "min_tier"),
        "clear_min_tier status reason notes",
    ),
)

cmd_campaign_add = hc.write(
    loyalty_campaigns.create_campaign,
    fields=(
        "code name multiplier_bps starts_on ends_on",
        ("source_kind", "source"),
        hc.NOTES,
    ),
)
cmd_campaign_list = hc.read(
    loyalty_campaigns.list_campaigns,
    fields=("status", ("source_kind", "source"), "from_on to_on"),
)
cmd_campaign_update = hc.write(
    loyalty_campaigns.update_campaign,
    positional="code",
    fields=(
        "name multiplier_bps starts_on ends_on",
        ("source_kind", "source"),
        "clear_source status reason notes",
    ),
)

cmd_earn_add = hc.write(
    loyalty_earns.create_earn,
    fields=(
        "code",
        ("member_code", "member"),
        ("source_kind", "source"),
        "spend_cents base_points earned_on expiry_months",
        ("reference", "reference", hc.text_or_blank),
        hc.NOTES,
    ),
)
cmd_earn_list = hc.read(
    loyalty_earns.list_earns,
    fields=(
        ("member_code", "member"),
        ("source_kind", "source"),
        "status from_on to_on as_of",
    ),
)
cmd_earn_void = hc.write(loyalty_earns.void_earn, positional="code", fields=("reason",))

cmd_redeem_add = hc.write(
    loyalty_redemptions.create_redemption,
    fields=(
        "code",
        ("member_code", "member"),
        ("reward_code", "reward"),
        "redeemed_on",
        hc.NOTES,
    ),
)
cmd_redeem_list = hc.read(
    loyalty_redemptions.list_redemptions,
    fields=(
        ("member_code", "member"),
        ("reward_code", "reward"),
        "status from_on to_on",
    ),
)
cmd_redeem_cancel = hc.write(
    loyalty_redemptions.cancel_redemption, positional="code", fields=("reason",)
)

cmd_statement = hc.read(
    loyalty_reports.statement, positional="code", fields=("from_on to_on",)
)
cmd_summary = hc.read(
    loyalty_reports.summary, fields=("as_of",), negative=hc.key_negative("attention")
)
cmd_tier_report = hc.read(
    loyalty_reports.tier_report,
    fields=("as_of",),
    negative=hc.key_negative("attention"),
)
cmd_liability = hc.read(
    loyalty_reports.liability,
    fields=("as_of point_value_cents",),
    negative=hc.key_negative("attention"),
)
cmd_expiry_report = hc.read(
    loyalty_reports.expiry_report,
    fields=("as_of within_days",),
    negative=hc.key_negative("attention"),
)
