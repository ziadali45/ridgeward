"""Argument definitions for the loyalty group.

Each leaf is one data row in the spec language shared with the
terrain parser: ``--flag!`` required, ``--flag:int`` typed,
``--flag:default:CHOICES`` a default plus a vocab_loyalty
choice tuple, ``--flag:flag`` a boolean switch, bare tokens
positionals. No leaf accepts a tier for a member: tier is
derived from rolling earn activity, never set.
"""

from __future__ import annotations

import argparse
from typing import Any

from ridgeward import handlers_loyalty as h
from ridgeward import vocab_loyalty
from ridgeward.parser_terrain import add_spec_group

_LEAVES: tuple[tuple[str, str, Any, str], ...] = (
    (
        "tier-add",
        "register a tier: exact threshold, multiplier bps, benefits",
        h.cmd_tier_add,
        "code --name! --threshold-points!:int --earn-multiplier-bps!:int "
        "--benefits --notes",
    ),
    (
        "tier-list",
        "tiers by threshold with derived member counts",
        h.cmd_tier_list,
        "--status:TIER_STATUSES --search --as-of",
    ),
    (
        "member-add",
        "enrol a member account, optionally linking a pass",
        h.cmd_member_add,
        "code --name! --email --pass --enrolled-on --notes",
    ),
    (
        "member-list",
        "accounts with derived tier and balance",
        h.cmd_member_list,
        "--status:MEMBER_STATUSES --tier --search --as-of",
    ),
    (
        "member-show",
        "one account: derived tier, balance, projection",
        h.cmd_member_show,
        "code --as-of",
    ),
    (
        "member-update",
        "correct, suspend, reactivate, or close an account",
        h.cmd_member_update,
        "code --name --email --status:MEMBER_STATUSES --reason --as-of --notes",
    ),
    (
        "member-link-pass",
        "link one active ticket pass, or clear the link",
        h.cmd_member_link_pass,
        "code --pass --clear:flag",
    ),
    (
        "reward-add",
        "catalogue a reward: points cost, cent value, tier gate",
        h.cmd_reward_add,
        "code --name! --kind!:REWARD_KINDS --points-cost!:int "
        "--value-cents!:int --min-tier --notes",
    ),
    (
        "reward-list",
        "rewards with redemption totals and cents per point",
        h.cmd_reward_list,
        "--kind:REWARD_KINDS --status:REWARD_STATUSES --search",
    ),
    (
        "reward-update",
        "reprice, re-gate, or retire a reward",
        h.cmd_reward_update,
        "code --name --points-cost:int --value-cents:int --min-tier "
        "--clear-min-tier:flag --status:REWARD_STATUSES --reason --notes",
    ),
    (
        "campaign-add",
        "bonus window: multiplier bps over exact dates",
        h.cmd_campaign_add,
        "code --name! --multiplier-bps!:int --starts-on! --ends-on! "
        "--source:EARN_SOURCES --notes",
    ),
    (
        "campaign-list",
        "campaigns with earn and member totals",
        h.cmd_campaign_list,
        "--status:CAMPAIGN_STATUSES --source:EARN_SOURCES --from-on --to-on",
    ),
    (
        "campaign-update",
        "retune a window or cancel a campaign",
        h.cmd_campaign_update,
        "code --name --multiplier-bps:int --starts-on --ends-on "
        "--source:EARN_SOURCES --clear-source:flag "
        "--status:CAMPAIGN_STATUSES --reason --notes",
    ),
    (
        "earn-add",
        "post an earn lot: spend or base points, exact expiry",
        h.cmd_earn_add,
        "code --member! --source!:EARN_SOURCES --spend-cents:int "
        "--base-points:int --earned-on --expiry-months:int=24 "
        "--reference --notes",
    ),
    (
        "earn-list",
        "earn lots with remaining points and expiry",
        h.cmd_earn_list,
        "--member --source:EARN_SOURCES --status:EARN_STATUSES "
        "--from-on --to-on --as-of",
    ),
    (
        "earn-void",
        "void an unredeemed earn lot, reason required",
        h.cmd_earn_void,
        "code --reason",
    ),
    (
        "redeem-add",
        "redeem a reward FIFO from unexpired lots",
        h.cmd_redeem_add,
        "code --member! --reward! --redeemed-on --notes",
    ),
    (
        "redeem-list",
        "redemptions with their FIFO allocations",
        h.cmd_redeem_list,
        "--member --reward --status:REDEMPTION_STATUSES --from-on --to-on",
    ),
    (
        "redeem-cancel",
        "cancel a redemption, restoring its lots",
        h.cmd_redeem_cancel,
        "code --reason",
    ),
    (
        "statement",
        "one member statement: opening to closing, exact",
        h.cmd_statement,
        "code --from-on --to-on",
    ),
    (
        "summary",
        "programme counts, points, liability; exits 1",
        h.cmd_summary,
        "--as-of",
    ),
    (
        "tier-report",
        "members per derived tier, downgrade risk; exits 1",
        h.cmd_tier_report,
        "--as-of",
    ),
    (
        "liability",
        "points outstanding times cent value; exits 1",
        h.cmd_liability,
        "--as-of --point-value-cents:int=1",
    ),
    (
        "expiry-report",
        "lots expiring inside a window; exits 1 when any",
        h.cmd_expiry_report,
        "--as-of --within-days:int=90",
    ),
    (
        "tier-update",
        "correct threshold, multiplier, benefits, or retire",
        h.cmd_tier_update,
        "code --name --threshold-points:int --earn-multiplier-bps:int "
        "--benefits --status:TIER_STATUSES --reason --notes",
    ),
)


def add_loyalty_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    add_spec_group(
        sub,
        name="loyalty",
        help_text="loyalty programme: tiers, members, points, rewards, campaigns",
        dest="loyalty_command",
        leaves=_LEAVES,
        vocab=vocab_loyalty,
    )
