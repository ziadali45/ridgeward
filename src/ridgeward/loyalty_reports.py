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

from ridgeward import timeutil, validation
from ridgeward.errors import ValidationError
from ridgeward.loyalty_common import (
    account_state,
    account_states,
    active_tiers,
    as_of_date,
    lots_with_remaining,
    num,
    remaining_on,
    state_or_blank,
)
from ridgeward.loyalty_members import get_member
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


def statement(
    conn: sqlite3.Connection,
    member_code: str,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """One member's dated point movements with exact balances.

    Earns add, completed redemptions subtract, and expiry
    subtracts what a lot still held on its last day; voided
    earns and cancelled redemptions show at zero delta, so the
    statement reconciles opening to closing to the point.
    """
    member = get_member(conn, member_code)
    start = (
        timeutil.parse_date(from_on, "from_on")
        if from_on
        else timeutil.parse_stored_date(str(member["enrolled_on"]))
    )
    end = timeutil.parse_date(to_on, "to_on") if to_on else timeutil.today_utc()
    if end < start:
        raise ValidationError(f"to_on {end} is before from_on {start}", code="invalid_interval")
    member_id = int(str(member["id"]))
    opening = num(account_state(conn, member_id, start - timedelta(days=1)), "balance_points")
    entries: list[dict[str, object]] = []
    totals = {"earned_points": 0, "redeemed_points": 0, "expired_points": 0, "voided_points": 0}
    for lot in lots_with_remaining(conn, member_id=member_id):
        earned = timeutil.parse_stored_date(str(lot["earned_on"]))
        expires = timeutil.parse_stored_date(str(lot["expires_on"]))
        if start <= earned <= end:
            posted = lot["status"] == "posted"
            entries.append(
                {
                    "date": str(lot["earned_on"]),
                    "kind": "earn",
                    "code": lot["code"],
                    "source_kind": lot["source_kind"],
                    "status": lot["status"],
                    "points_delta": num(lot, "points") if posted else 0,
                    "expires_on": lot["expires_on"],
                }
            )
            key = "earned_points" if posted else "voided_points"
            totals[key] += num(lot, "points")
        if lot["status"] == "posted" and start <= expires <= end:
            remaining = remaining_on(lot, expires)
            if remaining > 0 and earned <= expires:
                entries.append(
                    {
                        "date": str(lot["expires_on"]),
                        "kind": "expiry",
                        "code": lot["code"],
                        "source_kind": lot["source_kind"],
                        "status": "expired",
                        "points_delta": -remaining,
                        "expires_on": lot["expires_on"],
                    }
                )
                totals["expired_points"] += remaining
    rows = conn.execute(
        "SELECT d.code, d.points_cost, d.value_cents, d.redeemed_on, "
        "d.status, r.code AS reward_code FROM loyalty_redemptions d "
        "JOIN loyalty_rewards r ON r.id = d.reward_id "
        "WHERE d.member_id = ? AND d.redeemed_on BETWEEN ? AND ? "
        "ORDER BY d.redeemed_on, d.code",
        (member_id, timeutil.format_date(start), timeutil.format_date(end)),
    ).fetchall()
    for row in rows:
        completed = row["status"] == "completed"
        entries.append(
            {
                "date": str(row["redeemed_on"]),
                "kind": "redemption",
                "code": row["code"],
                "reward_code": row["reward_code"],
                "status": row["status"],
                "points_delta": -int(row["points_cost"]) if completed else 0,
                "value_cents": int(row["value_cents"]),
            }
        )
        if completed:
            totals["redeemed_points"] += int(row["points_cost"])
    order = {"earn": 0, "redemption": 1, "expiry": 2}
    entries.sort(key=lambda e: (str(e["date"]), order[str(e["kind"])], str(e["code"])))
    running = opening
    for entry in entries:
        running += int(str(entry["points_delta"]))
        entry["balance_after_points"] = running
    state = account_state(conn, member_id, end)
    return {
        "member_code": member["code"],
        "member_name": member["name"],
        "status": member["status"],
        "from_on": timeutil.format_date(start),
        "to_on": timeutil.format_date(end),
        "opening_balance_points": opening,
        "closing_balance_points": num(state, "balance_points"),
        "tier_code": state["tier_code"],
        "rolling_points": state["rolling_points"],
        **totals,
        "entries": entries,
    }


def summary(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    day = as_of_date(as_of)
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
    totals = dict.fromkeys(
        (
            "points_outstanding",
            "lifetime_earned_points",
            "lifetime_redeemed_points",
            "expired_points",
            "expiring_soon_points",
            "suspended_balance_points",
            "closed_balance_points",
        ),
        0,
    )
    for member, state in joined:
        by_status[str(member["status"])] += 1
        if member["status"] != "closed":
            tier_key = str(state["tier_code"] or "none")
            by_tier[tier_key] = by_tier.get(tier_key, 0) + 1
        totals["points_outstanding"] += num(state, "balance_points")
        for field in (
            "lifetime_earned_points",
            "lifetime_redeemed_points",
            "expired_points",
            "expiring_soon_points",
        ):
            totals[field] += num(state, field)
        if member["status"] in ("suspended", "closed"):
            totals[f"{member['status']}_balance_points"] += num(state, "balance_points")
    attention = sum(
        1
        for field in ("expiring_soon_points", "suspended_balance_points", "closed_balance_points")
        if totals[field] > 0
    )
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
        "attention": attention,
    }


def tier_report(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    """Members per derived tier, with downgrade projection."""
    day = as_of_date(as_of)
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
    day = as_of_date(as_of)
    value = validation.require_int(
        point_value_cents,
        "point_value_cents",
        minimum=0,
        maximum=MAX_POINT_VALUE_CENTS,
    )
    joined = _joined(conn, day)
    by_tier: dict[str, dict[str, object]] = {}
    totals = dict.fromkeys(
        (
            "points_outstanding",
            "expired_points",
            "expiring_soon_points",
            "suspended_balance_points",
            "closed_balance_points",
        ),
        0,
    )
    for member, state in joined:
        balance = num(state, "balance_points")
        totals["points_outstanding"] += balance
        for field in ("expired_points", "expiring_soon_points"):
            totals[field] += num(state, field)
        if member["status"] in ("suspended", "closed"):
            totals[f"{member['status']}_balance_points"] += balance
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
    attention = sum(
        1
        for field in ("expiring_soon_points", "suspended_balance_points", "closed_balance_points")
        if totals[field] > 0
    )
    return {
        "as_of": timeutil.format_date(day),
        "point_value_cents": value,
        **totals,
        "liability_cents": totals["points_outstanding"] * value,
        "redeemed_points": int(redeemed["points"]),
        "redeemed_value_cents": int(redeemed["cents"]),
        "by_tier": [by_tier[key] for key in sorted(by_tier)],
        "attention": attention,
    }


def expiry_report(
    conn: sqlite3.Connection,
    *,
    as_of: str | None = None,
    within_days: int = 90,
) -> dict[str, object]:
    """Lots expiring inside a window, remaining points exact."""
    day = as_of_date(as_of)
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
