"""Shared mechanics for the loyalty modules.

Exact point arithmetic (one half-up rounding after both
multipliers), calendar-month expiry, the rolling twelve-month
qualification window, derived tier and balance from earn lots
and FIFO allocations, and the best-campaign rule. The generic
register mechanics are reused from the dining and tour commons
rather than copied, as in the spa area.

Balance on a date is unexpired posted lots earned by then,
less completed redemption allocations against those lots
redeemed by then; an expired lot leaves both sides, so its
unredeemed remainder is exactly what expiry took. Tier is
derived from rolling earn activity alone: redemption and
expiry never demote, only the window rolling past old earns.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import timeutil
from ridgeward.errors import ConflictError
from ridgeward.loyalty_lots import active_tiers as active_tiers
from ridgeward.loyalty_lots import add_months as add_months
from ridgeward.loyalty_lots import derive_tier as derive_tier
from ridgeward.loyalty_lots import expiry_on as expiry_on
from ridgeward.loyalty_lots import lots_with_remaining as lots_with_remaining
from ridgeward.loyalty_lots import points_for as points_for
from ridgeward.loyalty_lots import remaining_on as remaining_on
from ridgeward.loyalty_lots import window_start as window_start
from ridgeward.loyalty_state import account_state as account_state
from ridgeward.loyalty_state import account_states as account_states
from ridgeward.loyalty_state import state_or_blank as state_or_blank
from ridgeward.stem_registers import StemRegisters
from ridgeward.ticketing_common import num

__all__ = [
    "account_state",
    "account_states",
    "active_tiers",
    "add_months",
    "apply_inline_update",
    "apply_register_update",
    "best_campaign",
    "derive_tier",
    "expiry_on",
    "fifo_plan",
    "lots_with_remaining",
    "move_status",
    "points_for",
    "register",
    "require_active_member",
    "state_or_blank",
    "window_start",
]


_stem = StemRegisters("loyalty", duplicate="duplicate_loyalty_{stem}_code")
register, move_status, apply_register_update, apply_inline_update, creator, updater = (
    _stem.mechanics()
)




def require_active_member(member: dict[str, object], action: str) -> None:
    """Only an active account earns or redeems; others refuse."""
    if member["status"] != "active":
        raise ConflictError(
            f"loyalty member {member['code']} is {member['status']} and cannot {action}",
            code="loyalty_member_not_active",
        )


def best_campaign(
    conn: sqlite3.Connection, source_kind: str, earned_on: date
) -> dict[str, object] | None:
    """Best active campaign covering a source on a date.

    Campaigns never stack: the highest multiplier wins, ties
    break by code, and a source-scoped campaign beats nothing
    but its own source. Cancelled campaigns never apply, even
    to a backdated earn inside their old window.
    """
    row = conn.execute(
        "SELECT id, code, multiplier_bps FROM loyalty_campaigns "
        "WHERE status = 'active' AND starts_on <= ? AND ends_on >= ? "
        "AND (source_kind IS NULL OR source_kind = ?) "
        "ORDER BY multiplier_bps DESC, code ASC LIMIT 1",
        (timeutil.format_date(earned_on), timeutil.format_date(earned_on), source_kind),
    ).fetchone()
    if row is None:
        return None
    return {
        "id": int(row["id"]),
        "code": str(row["code"]),
        "multiplier_bps": int(row["multiplier_bps"]),
    }


def fifo_plan(
    conn: sqlite3.Connection, member: dict[str, object], redeemed_on: date, cost: int
) -> list[dict[str, object]]:
    """FIFO allocation of a redemption across unexpired lots.

    Lots are taken earliest-expiry first (then earliest earn,
    then id), each up to its remaining points counting every
    completed redemption, so a backdated redemption cannot
    spend points a later-dated one already took. Insufficient
    unexpired balance refuses whole: no partial redemption,
    and the balance never goes negative.
    """
    plan: list[dict[str, object]] = []
    available = 0
    for lot in lots_with_remaining(conn, member_id=int(str(member["id"]))):
        if lot["status"] != "posted":
            continue
        earned_on = timeutil.parse_stored_date(str(lot["earned_on"]))
        expires_on = timeutil.parse_stored_date(str(lot["expires_on"]))
        if earned_on > redeemed_on or expires_on < redeemed_on:
            continue
        remaining = remaining_on(lot, date.max)
        if remaining <= 0:
            continue
        available += remaining
        if sum(num(entry, "points") for entry in plan) < cost:
            take = min(remaining, cost - sum(num(entry, "points") for entry in plan))
            plan.append(
                {
                    "earn_id": int(str(lot["id"])),
                    "earn_code": str(lot["code"]),
                    "points": take,
                    "expires_on": str(lot["expires_on"]),
                }
            )
    if available < cost:
        raise ConflictError(
            f"loyalty member {member['code']} has {available} unexpired points "
            f"on {redeemed_on}, redemption needs {cost}",
            code="insufficient_points",
        )
    return plan
