"""Unused guest value by instrument, on a stated anchor date.

Split from ``commerce_receivables``: loyalty and ticket-pass
points, spa package sessions, and parking permits guests hold
but have not spent. Receivables ageing stays there.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import commerce_common as cc
from ridgeward import timeutil, validation
from ridgeward.loyalty_liability import liability


def _spa_sessions_row(conn: sqlite3.Connection, day: str, horizon: str) -> dict[str, object]:
    """Unused spa package sessions, prorated from package price.

    Each active package contributes its remaining sessions at
    the per-session share of what was paid; sessions in a
    package expiring inside the horizon count as expiring.
    """
    units = value = expiring_units = expiring_value = 0
    for package in cc.query(
        conn,
        "SELECT sessions_total, sessions_used, price_cents, expires_on "
        "FROM spa_packages WHERE status = 'active' AND expires_on >= ?",
        (day,),
    ):
        remaining = int(package["sessions_total"]) - int(package["sessions_used"])
        if remaining <= 0:
            continue
        worth = cc.per_unit(int(package["price_cents"]) * remaining, int(package["sessions_total"]))
        units += remaining
        value += worth
        if str(package["expires_on"]) <= horizon:
            expiring_units += remaining
            expiring_value += worth
    return {
        "group": "spa_sessions",
        "units": units,
        "value_cents": value,
        "expiring_units": expiring_units,
        "expiring_value_cents": expiring_value,
    }


def unused_value(
    conn: sqlite3.Connection,
    *,
    as_of: str | None = None,
    point_value_cents: int = 1,
) -> dict[str, object]:
    """Value guests hold but have not spent, by instrument.

    Loyalty points at the stated cent value, ticket-pass
    points at the same value for comparability, spa package
    sessions prorated from package price, and parking permits
    prorated over their remaining validity. Each row states
    what expires within thirty days of the anchor; any such
    value exits 1, because breakage should be a decision,
    not a surprise.
    """
    anchor = cc.as_of_day(as_of)
    day = cc.day_text(anchor)
    horizon = cc.day_text(anchor + timedelta(days=30))
    value = validation.require_int(point_value_cents, "point_value_cents", minimum=0)
    loyalty = liability(conn, as_of=day, point_value_cents=value)
    rows: list[dict[str, object]] = [
        {
            "group": "loyalty_points",
            "units": cc.num(loyalty, "points_outstanding"),
            "value_cents": cc.num(loyalty, "liability_cents"),
            "expiring_units": cc.num(loyalty, "expiring_soon_points"),
            "expiring_value_cents": cc.num(loyalty, "expiring_soon_points") * value,
        }
    ]
    ticket = cc.query(
        conn,
        "SELECT COALESCE(SUM(points_balance), 0) AS units, "
        "COALESCE(SUM(CASE WHEN valid_until <= ? THEN points_balance ELSE 0 END), 0) "
        "AS expiring FROM ticket_passes WHERE status IN ('active', 'suspended') "
        "AND valid_until >= ? AND points_balance IS NOT NULL",
        (horizon, day),
    )[0]
    rows.append(
        {
            "group": "ticket_points",
            "units": int(ticket["units"]),
            "value_cents": int(ticket["units"]) * value,
            "expiring_units": int(ticket["expiring"]),
            "expiring_value_cents": int(ticket["expiring"]) * value,
        }
    )
    rows.append(_spa_sessions_row(conn, day, horizon))
    permit_units = permit_value = permit_expiring_units = permit_expiring_value = 0
    for permit in cc.query(
        conn,
        "SELECT price_cents, valid_from, valid_until FROM parking_permits "
        "WHERE status = 'active' AND valid_until >= ?",
        (day,),
    ):
        valid_from = timeutil.parse_stored_date(str(permit["valid_from"]))
        valid_until = timeutil.parse_stored_date(str(permit["valid_until"]))
        span = (valid_until - valid_from).days + 1
        remaining_days = (valid_until - max(anchor, valid_from)).days + 1
        worth = cc.per_unit(int(permit["price_cents"]) * remaining_days, span)
        permit_units += 1
        permit_value += worth
        if str(permit["valid_until"]) <= horizon:
            permit_expiring_units += 1
            permit_expiring_value += worth
    rows.append(
        {
            "group": "parking_permits",
            "units": permit_units,
            "value_cents": permit_value,
            "expiring_units": permit_expiring_units,
            "expiring_value_cents": permit_expiring_value,
        }
    )
    totals = cc.row_totals(rows, ("units", "value_cents", "expiring_units", "expiring_value_cents"))
    attention = 1 if totals["expiring_value_cents"] > 0 else 0
    return cc.window_payload(rows, totals, attention, as_of=day, point_value_cents=value)
