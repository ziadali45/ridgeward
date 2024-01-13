"""Loyalty member statement.

loyalty_reports aggregates the programme; this module renders
one member statement: lots, allocations, and the exact point
balance on a stated date."""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import timeutil
from ridgeward.errors import ValidationError
from ridgeward.loyalty_common import account_state, lots_with_remaining, remaining_on
from ridgeward.loyalty_members import get_member
from ridgeward.ticketing_common import num


def statement(
    conn: sqlite3.Connection,
    member_code: str,
    *,
    to_on: str | None = None,
    from_on: str | None = None,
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
