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
    loyalty_earn_admin,
    loyalty_earns,
    loyalty_liability,
    loyalty_member_link,
    loyalty_members,
    loyalty_redemption_cancel,
    loyalty_redemption_create,
    loyalty_redemptions,
    loyalty_reports,
    loyalty_rewards,
    loyalty_statement,
    loyalty_tiers,
)

cmd_tier_add = hc.write(
    loyalty_tiers.create_tier,
    "code name threshold_points earn_multiplier_bps",
    ("benefits", "benefits", hc.split_csv),
    hc.NOTES,
)
cmd_tier_list = hc.read(loyalty_tiers.list_tiers, "status search as_of")
cmd_tier_update = hc.write(
    loyalty_tiers.update_tier,
    "name threshold_points earn_multiplier_bps status reason notes",
    (
        "benefits",
        "benefits",
        lambda value: hc.split_csv(value) if isinstance(value, str) else None,
    ),
    positional="code",
)

cmd_member_add = hc.write(
    loyalty_members.create_member,
    "code name",
    hc.blank("email"),
    ("pass_code", "pass"),
    "enrolled_on",
    hc.NOTES,
)
cmd_member_list = hc.read(
    loyalty_members.list_members,
    "status search",
    ("tier_code", "tier"),
    "as_of",
)
cmd_member_show = hc.read(loyalty_members.member_view, "as_of", positional="code")
cmd_member_update = hc.write(
    loyalty_members.update_member,
    "name email status reason as_of notes",
    positional="code",
)
cmd_member_link_pass = hc.write(
    loyalty_member_link.link_pass,
    ("pass_code", "pass"),
    "clear",
    positional="code",
)

cmd_reward_add = hc.write(
    loyalty_rewards.create_reward,
    "code name kind points_cost value_cents",
    ("min_tier_code", "min_tier"),
    hc.NOTES,
)
cmd_reward_list = hc.read(loyalty_rewards.list_rewards, "kind status search")
cmd_reward_update = hc.write(
    loyalty_rewards.update_reward,
    "name points_cost value_cents",
    ("min_tier_code", "min_tier"),
    "clear_min_tier status reason notes",
    positional="code",
)

cmd_campaign_add = hc.write(
    loyalty_campaigns.create_campaign,
    "code name multiplier_bps starts_on ends_on",
    ("source_kind", "source"),
    hc.NOTES,
)
cmd_campaign_list = hc.read(
    loyalty_campaigns.list_campaigns,
    "status",
    ("source_kind", "source"),
    "from_on to_on",
)
cmd_campaign_update = hc.write(
    loyalty_campaigns.update_campaign,
    "name multiplier_bps starts_on ends_on",
    ("source_kind", "source"),
    "clear_source status reason notes",
    positional="code",
)

cmd_earn_add = hc.write(
    loyalty_earns.create_earn,
    "code",
    ("member_code", "member"),
    ("source_kind", "source"),
    "spend_cents base_points earned_on expiry_months",
    hc.blank("reference"),
    hc.NOTES,
)
cmd_earn_list = hc.read(
    loyalty_earn_admin.list_earns,
    ("member_code", "member"),
    ("source_kind", "source"),
    "status from_on to_on as_of",
)
cmd_earn_void = hc.write(loyalty_earn_admin.void_earn, "reason", positional="code")

cmd_redeem_add = hc.write(
    loyalty_redemption_create.create_redemption,
    "code",
    ("member_code", "member"),
    ("reward_code", "reward"),
    "redeemed_on",
    hc.NOTES,
)
cmd_redeem_list = hc.read(
    loyalty_redemptions.list_redemptions,
    ("member_code", "member"),
    ("reward_code", "reward"),
    "status from_on to_on",
)
cmd_redeem_cancel = hc.write(
    loyalty_redemption_cancel.cancel_redemption,
    "reason",
    positional="code",
)

cmd_statement = hc.read(loyalty_statement.statement, "from_on to_on", positional="code")
cmd_summary = hc.attention_read(loyalty_reports.summary, "as_of")
cmd_tier_report = hc.attention_read(loyalty_reports.tier_report, "as_of")
cmd_liability = hc.attention_read(loyalty_liability.liability, "as_of point_value_cents")
cmd_expiry_report = hc.attention_read(loyalty_liability.expiry_report, "as_of within_days")
