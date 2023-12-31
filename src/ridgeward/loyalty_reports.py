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
from datetime import date, timedelta

from ridgeward import dining_common as dc
from ridgeward import timeutil, validation
from ridgeward.loyalty_common import (
    account_states,
    active_tiers,
    lots_with_remaining,
    remaining_on,
    state_or_blank,
)
from ridgeward.ticketing_common import num
from ridgeward.vocab_loyalty import (
    DEFAULT_POINT_VALUE_CENTS,
    MAX_EXPIRY_REPORT_DAYS,
    MAX_POINT_VALUE_CENTS,
)


def _members(conn: sqlite3.Connection) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT id, code, name, status FROM loyalty_members ORDER BY code"
    ).fetchall()
    return [dict(row) for row in rows]


def _joined(
    conn: sqlite3.Connection, as_of: date
) -> list[tuple[dict[str, object], dict[str, object]]]:
    """Every member beside their derived state on a date."""
    states = account_states(conn, as_of)
    return [
        (member, state_or_blank(conn, states, int(str(member["id"])))) for member in _members(conn)
    ]


_ATTENTION_FIELDS = (
    "expiring_soon_points",
    "suspended_balance_points",
    "closed_balance_points",
)


def _balance_totals(
    joined: list[tuple[dict[str, object], dict[str, object]]],
    state_fields: tuple[str, ...],
) -> dict[str, int]:
    """Outstanding and status balances plus stated state sums.

    Summary and liability read the same joined member states;
    the aggregation lives once so the two reports can never
    disagree about a suspended or expiring balance.
    """
    totals = dict.fromkeys(("points_outstanding", *state_fields, *_ATTENTION_FIELDS[1:]), 0)
    for member, state in joined:
        balance = num(state, "balance_points")
        totals["points_outstanding"] += balance
        for field in state_fields:
            totals[field] += num(state, field)
        if member["status"] in ("suspended", "closed"):
            totals[f"{member['status']}_balance_points"] += balance
    return totals


def _attention(totals: dict[str, int]) -> int:
    """How many problem balances a report must answer for."""
    return sum(1 for field in _ATTENTION_FIELDS if totals[field] > 0)


def summary(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    day = dc.as_of_date(as_of)
    joined = _joined(conn, day)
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
    totals = _balance_totals(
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
        "attention": _attention(totals),
    }


def tier_report(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    """Members per derived tier, with downgrade projection."""
    day = dc.as_of_date(as_of)
    joined = [
        (member, state) for member, state in _joined(conn, day) if member["status"] != "closed"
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


def liability(
    conn: sqlite3.Connection,
    *,
    as_of: str | None = None,
    point_value_cents: int = DEFAULT_POINT_VALUE_CENTS,
) -> dict[str, object]:
    """Outstanding points valued exactly, split by derived tier."""
    day = dc.as_of_date(as_of)
    value = validation.require_int(
        point_value_cents,
        "point_value_cents",
        minimum=0,
        maximum=MAX_POINT_VALUE_CENTS,
    )
    joined = _joined(conn, day)
    by_tier: dict[str, dict[str, object]] = {}
    totals = _balance_totals(joined, ("expired_points", "expiring_soon_points"))
    for _member, state in joined:
        balance = num(state, "balance_points")
        key = str(state["tier_code"] or "none")
        bucket = by_tier.setdefault(
            key,
            {
                "tier_code": state["tier_code"],
                "members_count": 0,
                "points_outstanding": 0,
                "liability_cents": 0,
            },
        )
        bucket["members_count"] = num(bucket, "members_count") + 1
        bucket["points_outstanding"] = num(bucket, "points_outstanding") + balance
        bucket["liability_cents"] = num(bucket, "points_outstanding") * value
    redeemed = conn.execute(
        "SELECT COALESCE(SUM(value_cents), 0) AS cents, "
        "COALESCE(SUM(points_cost), 0) AS points FROM loyalty_redemptions "
        "WHERE status = 'completed' AND redeemed_on <= ?",
        (timeutil.format_date(day),),
    ).fetchone()
    return {
        "as_of": timeutil.format_date(day),
        "point_value_cents": value,
        **totals,
        "liability_cents": totals["points_outstanding"] * value,
        "redeemed_points": int(redeemed["points"]),
        "redeemed_value_cents": int(redeemed["cents"]),
        "by_tier": [by_tier[key] for key in sorted(by_tier)],
        "attention": _attention(totals),
    }


def expiry_report(
    conn: sqlite3.Connection,
    *,
    as_of: str | None = None,
    within_days: int = 90,
) -> dict[str, object]:
    """Lots expiring inside a window, remaining points exact."""
    day = dc.as_of_date(as_of)
    window = validation.require_int(
        within_days, "within_days", minimum=0, maximum=MAX_EXPIRY_REPORT_DAYS
    )
    horizon = day + timedelta(days=window)
    rows: list[dict[str, object]] = []
    for lot in lots_with_remaining(conn):
        if lot["status"] != "posted":
            continue
        earned = timeutil.parse_stored_date(str(lot["earned_on"]))
        expires = timeutil.parse_stored_date(str(lot["expires_on"]))
        if earned > day or not day <= expires <= horizon:
            continue
        remaining = remaining_on(lot, day)
        if remaining <= 0:
            continue
        rows.append(
            {
                "member_code": lot["member_code"],
                "earn_code": lot["code"],
                "source_kind": lot["source_kind"],
                "points_remaining": remaining,
                "earned_on": lot["earned_on"],
                "expires_on": lot["expires_on"],
                "days_to_expiry": (expires - day).days,
            }
        )
    rows.sort(key=lambda r: (str(r["expires_on"]), str(r["earn_code"])))
    return {
        "as_of": timeutil.format_date(day),
        "within_days": window,
        "lots": rows,
        "lots_count": len(rows),
        "members_count": len({str(row["member_code"]) for row in rows}),
        "points_expiring": sum(num(row, "points_remaining") for row in rows),
        "attention": len(rows),
    }
