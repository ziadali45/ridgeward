"""Derived loyalty account state: tier, balance, expiry figures.

Balance on a date is unexpired posted lots earned by then,
less completed redemption allocations against those lots
redeemed by then; an expired lot leaves both sides, so its
unredeemed remainder is exactly what expiry took. Tier is
derived from rolling earn activity alone: redemption and
expiry never demote, only the window rolling past old earns.
``loyalty_common`` re-exports these names beside the campaign
and FIFO rules.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from ridgeward import timeutil
from ridgeward.loyalty_lots import (
    active_tiers,
    derive_tier,
    lots_with_remaining,
    remaining_on,
    window_start,
)
from ridgeward.ticketing_common import num
from ridgeward.vocab_loyalty import (
    BASE_MULTIPLIER_BPS,
    DOWNGRADE_PROJECTION_DAYS,
    EXPIRY_WARNING_DAYS,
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
