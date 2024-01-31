"""Loyalty point arithmetic: expiry, tiers, and earn lots.

Calendar-month expiry, the rolling twelve-month qualification
window, exact point arithmetic (one half-up rounding after both
multipliers), derived tier from rolling earn activity, and earn
lots with their FIFO redemption allocations attached.
``loyalty_common`` re-exports these names and builds account
states, campaign choice, and FIFO plans on top of them.
"""

from __future__ import annotations

import calendar
import sqlite3
from datetime import date, timedelta
from typing import cast

from ridgeward import timeutil
from ridgeward.dining_common import ratio_round, stored_list
from ridgeward.ticketing_common import num
from ridgeward.vocab_loyalty import BASE_MULTIPLIER_BPS, QUALIFICATION_MONTHS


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


def derive_tier(tiers: list[dict[str, object]], rolling_points: int) -> dict[str, object] | None:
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
