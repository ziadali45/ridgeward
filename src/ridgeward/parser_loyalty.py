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
