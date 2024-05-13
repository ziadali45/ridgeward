"""Loyalty reports: statement, summary, tiers, liability, expiry.

Every figure is exact integer points or cents derived from
lots and allocations on a stated date. Liability is points
outstanding times a stated cent value per point, never a
float. Problem reports answer negative: a summary or
liability with points expiring inside the warning window, a
suspended or closed balance, a tier report with members
projected to downgrade, and an expiry report that found lots
all exit 1.
"""

from __future__ import annotations

import sqlite3

from ridgeward import dining_common as dc
from ridgeward import timeutil
from ridgeward.loyalty_common import (
    active_tiers,
)
from ridgeward.loyalty_liability import attention_count, balance_totals, joined_members
from ridgeward.ticketing_common import num
from ridgeward.vocab_loyalty import (
    DEFAULT_POINT_VALUE_CENTS,
)


def summary(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    day = dc.as_of_date(as_of)
    joined = joined_members(conn, day)
    counts = conn.execute(
        "SELECT "
        "(SELECT COUNT(*) FROM loyalty_tiers WHERE status = 'active') AS tiers_active, "
        "(SELECT COUNT(*) FROM loyalty_rewards WHERE status = 'active') "
        "AS rewards_active, "
        "(SELECT COUNT(*) FROM loyalty_campaigns WHERE status = 'active' "
        "AND starts_on <= ? AND ends_on >= ?) AS campaigns_live",
        (timeutil.format_date(day), timeutil.format_date(day)),
    ).fetchone()
    by_status = dict.fromkeys(("active", "suspended", "closed"), 0)
    by_tier: dict[str, int] = {}
    totals = balance_totals(
        joined,
        (
            "lifetime_earned_points",
            "lifetime_redeemed_points",
            "expired_points",
            "expiring_soon_points",
        ),
    )
    for member, state in joined:
        by_status[str(member["status"])] += 1
        if member["status"] != "closed":
            tier_key = str(state["tier_code"] or "none")
            by_tier[tier_key] = by_tier.get(tier_key, 0) + 1
    return {
        "as_of": timeutil.format_date(day),
        "members_total": len(joined),
        "members_by_status": by_status,
        "members_by_tier": by_tier,
        "tiers_active": int(counts["tiers_active"]),
        "rewards_active": int(counts["rewards_active"]),
        "campaigns_live": int(counts["campaigns_live"]),
        **totals,
        "liability_cents": totals["points_outstanding"] * DEFAULT_POINT_VALUE_CENTS,
        "attention": attention_count(totals),
    }


def tier_report(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    """Members per derived tier, with downgrade projection."""
    day = dc.as_of_date(as_of)
    joined = [
        (member, state)
        for member, state in joined_members(conn, day)
        if member["status"] != "closed"
    ]
    rows: list[dict[str, object]] = []
    for tier in active_tiers(conn):
        holders = [s for _, s in joined if s["tier_code"] == tier["code"]]
        rows.append(
            {
                "tier_code": tier["code"],
                "tier_name": tier["name"],
                "threshold_points": tier["threshold_points"],
                "earn_multiplier_bps": tier["earn_multiplier_bps"],
                "benefits": tier["benefits"],
                "members_count": len(holders),
                "rolling_points_total": sum(num(s, "rolling_points") for s in holders),
                "balance_points": sum(num(s, "balance_points") for s in holders),
                "downgrade_risk_members": sum(1 for s in holders if s["downgrade_risk"]),
            }
        )
    risk = [
        {
            "member_code": member["code"],
            "tier_code": state["tier_code"],
            "projected_tier_code": state["projected_tier_code"],
            "rolling_points": state["rolling_points"],
            "rolling_projected_points": state["rolling_projected_points"],
        }
        for member, state in joined
        if state["downgrade_risk"]
    ]
    return {
        "as_of": timeutil.format_date(day),
        "tiers": rows,
        "unqualified_members": sum(1 for _, s in joined if s["tier_code"] is None),
        "downgrade_risk": risk,
        "attention": len(risk),
    }
