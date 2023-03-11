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
from ridgeward import loyalty_tiers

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
