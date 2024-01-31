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
from datetime import date, timedelta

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
from ridgeward.stem_registers import StemRegisters
from ridgeward.ticketing_common import num
from ridgeward.vocab_loyalty import (
    BASE_MULTIPLIER_BPS,
    DOWNGRADE_PROJECTION_DAYS,
    EXPIRY_WARNING_DAYS,
)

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


def _blank_state() -> dict[str, object]:
    return {
        "rolling_points": 0,
        "rolling_projected_points": 0,
        "balance_points": 0,
        "lifetime_earned_points": 0,
        "lifetime_redeemed_points": 0,
        "expired_points": 0,
        "expiring_soon_points": 0,
    }


def account_states(conn: sqlite3.Connection, as_of: date) -> dict[int, dict[str, object]]:
    """Derived tier and balance figures for every member account.

    One pass over lots and allocations, no per-member queries.
    ``expiring_soon_points`` counts remaining points in lots
    expiring within the warning window after the as-of date;
    ``expired_points`` is what expiry already took unredeemed.
    The projection assumes no new earns for the downgrade
    horizon, so a member whose old earns roll out of the
    window is flagged before the downgrade lands.
    """
    tiers = active_tiers(conn)
    start = window_start(as_of)
    projected_day = as_of + timedelta(days=DOWNGRADE_PROJECTION_DAYS)
    projected_start = window_start(projected_day)
    warning_end = as_of + timedelta(days=EXPIRY_WARNING_DAYS)
    states: dict[int, dict[str, object]] = {}
    for lot in lots_with_remaining(conn):
        if lot["status"] != "posted":
            continue
        earned_on = timeutil.parse_stored_date(str(lot["earned_on"]))
        if earned_on > as_of:
            continue
        expires_on = timeutil.parse_stored_date(str(lot["expires_on"]))
        state = states.setdefault(int(str(lot["member_id"])), _blank_state())
        points = num(lot, "points")
        state["lifetime_earned_points"] = num(state, "lifetime_earned_points") + points
        if earned_on >= start:
            state["rolling_points"] = num(state, "rolling_points") + points
        if earned_on >= projected_start:
            state["rolling_projected_points"] = num(state, "rolling_projected_points") + points
        remaining = remaining_on(lot, as_of)
        state["lifetime_redeemed_points"] = num(state, "lifetime_redeemed_points") + (
            points - remaining
        )
        if expires_on >= as_of:
            state["balance_points"] = num(state, "balance_points") + remaining
            if expires_on <= warning_end:
                state["expiring_soon_points"] = num(state, "expiring_soon_points") + remaining
        else:
            state["expired_points"] = num(state, "expired_points") + remaining_on(lot, expires_on)
    for state in states.values():
        _finish_state(state, tiers)
    return states


def _finish_state(state: dict[str, object], tiers: list[dict[str, object]]) -> None:
    """Attach derived tier, next tier, and downgrade projection."""
    rolling = num(state, "rolling_points")
    tier = derive_tier(tiers, rolling)
    projected = derive_tier(tiers, num(state, "rolling_projected_points"))
    state["tier_code"] = tier["code"] if tier else None
    state["tier_name"] = tier["name"] if tier else None
    state["tier_threshold_points"] = tier["threshold_points"] if tier else None
    state["tier_multiplier_bps"] = tier["earn_multiplier_bps"] if tier else BASE_MULTIPLIER_BPS
    state["benefits"] = tier["benefits"] if tier else []
    following = next((t for t in tiers if num(t, "threshold_points") > rolling), None)
    state["next_tier_code"] = following["code"] if following else None
    state["points_to_next_tier"] = (
        num(following, "threshold_points") - rolling if following else None
    )
    state["projected_tier_code"] = projected["code"] if projected else None
    current_threshold = num(tier, "threshold_points") if tier else -1
    projected_threshold = num(projected, "threshold_points") if projected else -1
    state["downgrade_risk"] = projected_threshold < current_threshold


def account_state(conn: sqlite3.Connection, member_id: int, as_of: date) -> dict[str, object]:
    """One member's derived figures, zero-filled with no lots."""
    states = account_states(conn, as_of)
    state = states.get(member_id)
    if state is None:
        state = _blank_state()
        _finish_state(state, active_tiers(conn))
    return state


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


def state_or_blank(
    conn: sqlite3.Connection,
    states: dict[int, dict[str, object]],
    member_id: int,
) -> dict[str, object]:
    """A batch state, or the zero state for a lotless member."""
    state = states.get(member_id)
    if state is not None:
        return dict(state)
    blank = _blank_state()
    _finish_state(blank, active_tiers(conn))
    return blank
