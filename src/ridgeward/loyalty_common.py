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

import calendar
import sqlite3
from datetime import date, timedelta
from typing import cast

from ridgeward import records, timeutil
from ridgeward.dining_common import (
    apply_updates,
    as_of_date,
    clean_name,
    clean_notes,
    clean_set,
    date_range,
    list_params,
    ratio_round,
    require_reason,
    stored_list,
    window_bounds,
)
from ridgeward.dining_common import create_coded as _create_coded
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.ticketing_common import num
from ridgeward.tour_common import audit_status as _audit_status
from ridgeward.tour_common import window_rows
from ridgeward.vocab_loyalty import (
    BASE_MULTIPLIER_BPS,
    DOWNGRADE_PROJECTION_DAYS,
    EXPIRY_WARNING_DAYS,
    QUALIFICATION_MONTHS,
)

__all__ = [
    "account_state",
    "account_states",
    "active_tiers",
    "add_months",
    "apply_register_update",
    "apply_updates",
    "as_of_date",
    "best_campaign",
    "clean_name",
    "clean_notes",
    "clean_set",
    "date_range",
    "derive_tier",
    "expiry_on",
    "fifo_plan",
    "list_params",
    "lots_with_remaining",
    "move_status",
    "num",
    "points_for",
    "ratio_round",
    "register",
    "require_active_member",
    "require_reason",
    "state_or_blank",
    "stored_list",
    "window_bounds",
    "window_rows",
    "window_start",
]


def register(
    store: Store, actor: str, stem: str, code: str, sql: str, values: tuple[object, ...]
) -> None:
    """Create one coded loyalty row, names derived from its stem."""
    _create_coded(
        store,
        actor,
        table=f"loyalty_{stem}s",
        entity=f"loyalty_{stem}",
        label=f"loyalty {stem}",
        duplicate_code=f"duplicate_loyalty_{stem}_code",
        code=code,
        sql=sql,
        values=values,
    )


def move_status(
    store: Store,
    actor: str,
    stem: str,
    record: dict[str, object],
    status: str,
    reason: str,
    extra: dict[str, object] | None = None,
) -> None:
    """Move one coded loyalty row's status, audited, stem-named."""
    _audit_status(
        store,
        actor,
        table=f"loyalty_{stem}s",
        entity=f"loyalty_{stem}",
        record=record,
        status=status,
        reason=reason,
        extra=extra,
    )


def add_months(day: date, months: int) -> date:
    """A calendar month shift, clamping to the month's last day.

    31 January plus one month is 28 February in a common year;
    29 February 2024 plus twelve months is 28 February 2025.
    """
    total = day.year * 12 + (day.month - 1) + months
    year, month_zero = divmod(total, 12)
    month = month_zero + 1
    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last))


def expiry_on(earned_on: date, expiry_months: int) -> date:
    """Last day a lot may be redeemed, inclusive.

    Earned 15 January with twelve expiry months, the lot lives
    through 14 January next year: a full twelve months of use,
    never a day more.
    """
    return add_months(earned_on, expiry_months) - timedelta(days=1)


def window_start(as_of: date) -> date:
    """First earn date inside the rolling qualification window."""
    return add_months(as_of, -QUALIFICATION_MONTHS) + timedelta(days=1)


def points_for(base_points_x100: int, tier_bps: int, campaign_bps: int) -> int:
    """Final points from base, tier, and campaign multipliers.

    Base travels in hundredths of a point (spend cents are
    already hundredths at one point per 100 cents), both
    multipliers are basis points, and one half-up rounding
    lands the exact integer: 10,050 cents at 1.25x tier and
    2.0x campaign is 100.50 * 2.5 = 251.25, posted as 251.
    """
    return ratio_round(
        base_points_x100 * tier_bps * campaign_bps,
        100 * BASE_MULTIPLIER_BPS * BASE_MULTIPLIER_BPS,
    )


def active_tiers(conn: sqlite3.Connection) -> list[dict[str, object]]:
    """Active tiers ascending by exact threshold points."""
    rows = conn.execute(
        "SELECT id, code, name, threshold_points, earn_multiplier_bps, benefits "
        "FROM loyalty_tiers WHERE status = 'active' ORDER BY threshold_points, code"
    ).fetchall()
    return [
        {
            "id": int(row["id"]),
            "code": str(row["code"]),
            "name": str(row["name"]),
            "threshold_points": int(row["threshold_points"]),
            "earn_multiplier_bps": int(row["earn_multiplier_bps"]),
            "benefits": stored_list(row["benefits"]),
        }
        for row in rows
    ]


def derive_tier(
    tiers: list[dict[str, object]], rolling_points: int
) -> dict[str, object] | None:
    """Highest active tier whose threshold rolling points meet."""
    earned: dict[str, object] | None = None
    for tier in tiers:
        if rolling_points >= num(tier, "threshold_points"):
            earned = tier
    return earned


def _allocations_by_earn(
    conn: sqlite3.Connection,
) -> dict[int, list[tuple[date, int]]]:
    """Completed redemption allocations grouped by earn lot."""
    grouped: dict[int, list[tuple[date, int]]] = {}
    rows = conn.execute(
        "SELECT a.earn_id, a.points, r.redeemed_on "
        "FROM loyalty_redemption_allocations a "
        "JOIN loyalty_redemptions r ON r.id = a.redemption_id "
        "WHERE r.status = 'completed' ORDER BY r.redeemed_on, a.id"
    ).fetchall()
    for row in rows:
        grouped.setdefault(int(row["earn_id"]), []).append(
            (timeutil.parse_stored_date(str(row["redeemed_on"])), int(row["points"]))
        )
    return grouped


def lots_with_remaining(
    conn: sqlite3.Connection, *, member_id: int | None = None
) -> list[dict[str, object]]:
    """Every earn lot with its allocation history attached.

    ``remaining_as_of`` is not baked in: each lot carries the
    dated completed allocations against it, and callers state
    the date they are answering for, so a statement, a balance,
    and an expiry report can never disagree about a lot.
    """
    sql = (
        "SELECT e.*, m.code AS member_code, c.code AS campaign_code "
        "FROM loyalty_earns e JOIN loyalty_members m ON m.id = e.member_id "
        "LEFT JOIN loyalty_campaigns c ON c.id = e.campaign_id "
    )
    params: tuple[object, ...] = ()
    if member_id is not None:
        sql += "WHERE e.member_id = ? "
        params = (member_id,)
    sql += "ORDER BY e.expires_on, e.earned_on, e.id"
    allocations = _allocations_by_earn(conn)
    lots: list[dict[str, object]] = []
    for row in conn.execute(sql, params).fetchall():
        lot = dict(row)
        lot["allocations"] = allocations.get(int(row["id"]), [])
        lots.append(lot)
    return lots


def remaining_on(lot: dict[str, object], as_of: date) -> int:
    """A lot's unredeemed points counting redemptions to a date."""
    allocations = cast(list[tuple[date, int]], lot["allocations"])
    taken = sum(points for redeemed_on, points in allocations if redeemed_on <= as_of)
    return num(lot, "points") - taken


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


def account_states(
    conn: sqlite3.Connection, as_of: date
) -> dict[int, dict[str, object]]:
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
            state["rolling_projected_points"] = (
                num(state, "rolling_projected_points") + points
            )
        remaining = remaining_on(lot, as_of)
        state["lifetime_redeemed_points"] = num(
            state, "lifetime_redeemed_points"
        ) + (points - remaining)
        if expires_on >= as_of:
            state["balance_points"] = num(state, "balance_points") + remaining
            if expires_on <= warning_end:
                state["expiring_soon_points"] = (
                    num(state, "expiring_soon_points") + remaining
                )
        else:
            state["expired_points"] = num(state, "expired_points") + remaining_on(
                lot, expires_on
            )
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
    state["tier_multiplier_bps"] = (
        tier["earn_multiplier_bps"] if tier else BASE_MULTIPLIER_BPS
    )
    state["benefits"] = tier["benefits"] if tier else []
    following = next(
        (t for t in tiers if num(t, "threshold_points") > rolling), None
    )
    state["next_tier_code"] = following["code"] if following else None
    state["points_to_next_tier"] = (
        num(following, "threshold_points") - rolling if following else None
    )
    state["projected_tier_code"] = projected["code"] if projected else None
    current_threshold = num(tier, "threshold_points") if tier else -1
    projected_threshold = num(projected, "threshold_points") if projected else -1
    state["downgrade_risk"] = projected_threshold < current_threshold


def account_state(
    conn: sqlite3.Connection, member_id: int, as_of: date
) -> dict[str, object]:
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


def apply_register_update(
    store: Store,
    actor: str,
    stem: str,
    record: dict[str, object],
    updates: dict[str, object],
    *,
    status: str | None,
    reason: str,
    transitions: dict[str, tuple[str, ...]],
    label: str,
) -> None:
    """Field corrections plus an optional audited status move.

    Restating the current status with no field change is a
    no-op refusal; a real move follows the transition table
    and records its reason. Runs in the caller's transaction,
    after any domain check that must see the pre-update row.
    """
    if status is None and not updates:
        raise ValidationError("nothing to update", code="no_changes")
    if updates:
        apply_updates(
            store,
            actor,
            table=f"loyalty_{stem}s",
            entity=f"loyalty_{stem}",
            record=record,
            updates=updates,
        )
    if status is not None and status != record["status"]:
        records.require_transition(transitions, record, status, label)
        move_status(store, actor, stem, record, status, reason)
    elif status is not None and not updates:
        raise ValidationError("nothing to update", code="no_changes")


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
