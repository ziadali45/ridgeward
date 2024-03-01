"""Commerce parking yield: net cents per space-day, per lot.

Split from commerce_yield_day, which keeps spa and tour
day-visit yield. Net is the parking area's own by-lot
revenue (permits, exits, and tows) over the window; the
denominator is lot spaces times window days, stated per
lot so a full small lot is never averaged into a big one.
"""

from __future__ import annotations

import sqlite3

from ridgeward import commerce_common as cc
from ridgeward import parking_revenue


def parking_yield(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Net parking cents per space-day, per lot.

    Net is the parking area's own by-lot revenue (permits,
    exit charges, overstay, lost tickets, tow fees, refunds
    netted; all-lots permits stay under ``ALL`` with no space
    denominator). Space-days are lot capacity times window
    days, so a big empty lot cannot hide behind a busy small
    one. Overstay share states how much net came from stays
    that outran the maximum.
    """

    first, last = cc.required_window(from_on, to_on)
    days = (last - first).days + 1
    revenue = parking_revenue.revenue(
        conn, by="lot", from_on=cc.day_text(first), to_on=cc.day_text(last)
    )
    money_by_lot = {str(row["group"]): row for row in cc.rows_of(revenue)}
    lots = cc.query(
        conn, "SELECT code, capacity, ev_spaces, accessible_spaces FROM parking_lots ORDER BY code"
    )
    stays = cc.query(
        conn,
        "SELECT l.code AS lot, COUNT(*) AS exits, "
        "COALESCE(SUM(e.duration_minutes), 0) AS stay_minutes, "
        "COALESCE(SUM(e.overstay_minutes > 0), 0) AS overstays "
        "FROM parking_entries e JOIN parking_lots l ON l.id = e.lot_id "
        "WHERE e.status = 'exited' AND date(e.exited_at) >= ? AND date(e.exited_at) <= ? "
        "GROUP BY l.code",
        (cc.day_text(first), cc.day_text(last)),
    )
    stays_by_lot = {str(row["lot"]): row for row in stays}
    rows: list[dict[str, object]] = []
    for lot in lots:
        code = str(lot["code"])
        capacity = int(lot["capacity"])
        money = money_by_lot.get(code, {})
        stay = stays_by_lot.get(code)
        net = cc.num(money, "net_cents") if money else 0
        exits = int(stay["exits"]) if stay else 0
        rows.append(
            {
                "group": code,
                "capacity": capacity,
                "ev_spaces": int(lot["ev_spaces"]),
                "accessible_spaces": int(lot["accessible_spaces"]),
                "space_days": capacity * days,
                "exits": exits,
                "overstays": int(stay["overstays"]) if stay else 0,
                "average_stay_minutes_x10": cc.average_x10(
                    int(stay["stay_minutes"]) if stay else 0, exits
                ),
                "permit_cents": cc.num(money, "permit_cents") if money else 0,
                "overstay_cents": cc.num(money, "overstay_cents") if money else 0,
                "net_cents": net,
                "net_per_space_day_cents": cc.per_unit(net, capacity * days),
                "overstay_bps": cc.bps(cc.num(money, "overstay_cents") if money else 0, net),
                "exits_per_space_day_x100": cc.per_unit(exits * 100, capacity * days),
            }
        )
    if "ALL" in money_by_lot:
        money = money_by_lot["ALL"]
        rows.append(
            {
                "group": "ALL",
                "capacity": 0,
                "ev_spaces": 0,
                "accessible_spaces": 0,
                "space_days": 0,
                "exits": 0,
                "overstays": 0,
                "average_stay_minutes_x10": 0,
                "permit_cents": cc.num(money, "permit_cents"),
                "overstay_cents": 0,
                "net_cents": cc.num(money, "net_cents"),
                "net_per_space_day_cents": 0,
                "overstay_bps": 0,
                "exits_per_space_day_x100": 0,
            }
        )
    totals = cc.row_totals(rows, ("capacity", "space_days", "exits", "overstays", "net_cents"))
    totals["net_per_space_day_cents"] = cc.per_unit(totals["net_cents"], totals["space_days"])
    return cc.window_payload(
        rows,
        totals,
        sum(1 for row in rows if cc.num(row, "net_cents") < 0),
        from_on=cc.day_text(first),
        to_on=cc.day_text(last),
        days=days,
    )
