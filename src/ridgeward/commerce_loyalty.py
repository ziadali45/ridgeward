"""Commerce loyalty reports: liability movement and tier drift.

The loyalty area states balances on a date; commerce states
how the liability moved between two dates and whether the
movement foots. Opening plus earned less redeemed less
expired equals closing, to the point, using the same lot and
allocation derivation the loyalty reports use -- a second
balance implementation would be a second chance to disagree
about what the programme owes.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from ridgeward import commerce_common as cc
from ridgeward import timeutil, validation
from ridgeward.loyalty_common import lots_with_remaining, remaining_on


def _balance_on(lots: list[dict[str, object]], day: date) -> int:
    """Points outstanding on a day: posted, earned, unexpired lots."""
    total = 0
    for lot in lots:
        if lot["status"] != "posted":
            continue
        earned = timeutil.parse_stored_date(str(lot["earned_on"]))
        expires = timeutil.parse_stored_date(str(lot["expires_on"]))
        if earned <= day <= expires:
            total += remaining_on(lot, day)
    return total


def loyalty_movement(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
    point_value_cents: int = 1,
) -> dict[str, object]:
    """Opening to closing loyalty liability over a stated window.

    Earned counts posted lots earned in the window, redeemed
    counts completed redemptions, expired counts what lots
    still held on their last valid day when that day fell
    inside the movement. Voided earns state separately and
    never enter the identity. Breakage is expired over
    opening plus earned; points expiring within thirty days
    after the window exit 1.
    """
    first, last = cc.required_window(from_on, to_on)
    value = validation.require_int(point_value_cents, "point_value_cents", minimum=0)
    lots = lots_with_remaining(conn)
    opening = _balance_on(lots, first - timedelta(days=1))
    closing = _balance_on(lots, last)
    earned = 0
    voided = 0
    expired = 0
    expiring_soon = 0
    by_source: dict[str, dict[str, int]] = {}
    for lot in lots:
        earned_on = timeutil.parse_stored_date(str(lot["earned_on"]))
        expires_on = timeutil.parse_stored_date(str(lot["expires_on"]))
        points = cc.num(lot, "points")
        if first <= earned_on <= last:
            if lot["status"] == "posted":
                earned += points
                bucket = by_source.setdefault(
                    str(lot["source_kind"]), {"lots": 0, "points": 0}
                )
                bucket["lots"] += 1
                bucket["points"] += points
            else:
                voided += points
        if lot["status"] == "posted" and first - timedelta(days=1) <= expires_on < last:
            expired += remaining_on(lot, expires_on)
        if lot["status"] == "posted" and last < expires_on <= last + timedelta(days=30):
            expiring_soon += remaining_on(lot, last)
    redemption_rows = cc.query(
        conn,
        "SELECT w.code AS reward, COUNT(*) AS redemptions, "
        "SUM(r.points_cost) AS points, SUM(r.value_cents) AS value_cents "
        "FROM loyalty_redemptions r JOIN loyalty_rewards w ON w.id = r.reward_id "
        "WHERE r.status = 'completed' AND r.redeemed_on >= ? AND r.redeemed_on <= ? "
        "GROUP BY w.code ORDER BY w.code",
        (cc.day_text(first), cc.day_text(last)),
    )
    redeemed = sum(int(row["points"]) for row in redemption_rows)
    redeemed_value = sum(int(row["value_cents"]) for row in redemption_rows)
    available = opening + earned
    return {
        "from_on": cc.day_text(first),
        "to_on": cc.day_text(last),
        "point_value_cents": value,
        "opening_points": opening,
        "earned_points": earned,
        "redeemed_points": redeemed,
        "expired_points": expired,
        "voided_points": voided,
        "closing_points": closing,
        "reconciles": opening + earned - redeemed - expired == closing,
        "opening_liability_cents": opening * value,
        "closing_liability_cents": closing * value,
        "liability_movement_cents": (closing - opening) * value,
        "redeemed_value_cents": redeemed_value,
        "breakage_bps": cc.bps(expired, available),
        "redemption_bps": cc.bps(redeemed, available),
        "expiring_within_30_days_points": expiring_soon,
        "earn_rows": [
            {"group": source, **figures} for source, figures in sorted(by_source.items())
        ],
        "redemption_rows": [
            {
                "group": str(row["reward"]),
                "redemptions": int(row["redemptions"]),
                "points": int(row["points"]),
                "value_cents": int(row["value_cents"]),
            }
            for row in redemption_rows
        ],
        "attention": 1 if expiring_soon > 0 else 0,
    }
