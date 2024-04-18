"""Commerce kids classroom yield: places filled against places offered.

Split from commerce_capacity_gates: ticket gate and event
seat capacity stay there; the classroom leaf keeps the
kids area money definition and states its denominator.
"""

from __future__ import annotations

import sqlite3

from ridgeward import commerce_common as cc


def kids_yield(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Enrolment fill against room-day capacity, per programme.

    Capacity counts each room once per session date the
    programme actually ran in it, so two programmes sharing a
    room on one day each state the room they used. Net is
    total less refund plus late fees, matching kids revenue;
    sibling discount divides by stated price.
    """
    start, end = cc.window(from_on, to_on)
    enrolments = cc.query(
        conn,
        "SELECT p.code AS programme, e.session_date, r.code AS room, r.capacity, "
        "e.status, e.price_cents, e.discount_cents, e.total_cents, e.refund_cents, "
        "COALESCE(a.late_fee_cents, 0) AS late_fee_cents "
        "FROM kids_enrolments e JOIN kids_programmes p ON p.id = e.programme_id "
        "JOIN kids_rooms r ON r.id = e.room_id "
        "LEFT JOIN kids_attendance a ON a.enrolment_id = e.id "
        "WHERE (? IS NULL OR e.session_date >= ?) AND (? IS NULL OR e.session_date <= ?) "
        "ORDER BY p.code, e.session_date, e.id",
        (start, start, end, end),
    )
    figures_by: dict[str, dict[str, int]] = {}
    room_days_by: dict[str, dict[tuple[str, str], int]] = {}
    for entry in enrolments:
        code = str(entry["programme"])
        figures = figures_by.setdefault(
            code,
            dict.fromkeys(
                (
                    "enrolments",
                    "live",
                    "cancelled",
                    "price_cents",
                    "discount_cents",
                    "net_cents",
                    "late_fee_cents",
                ),
                0,
            ),
        )
        live = entry["status"] == "enrolled"
        figures["enrolments"] += 1
        figures["live"] += 1 if live else 0
        figures["cancelled"] += 0 if live else 1
        for field in ("price_cents", "discount_cents", "late_fee_cents"):
            figures[field] += int(entry[field])
        figures["net_cents"] += (
            int(entry["total_cents"]) - int(entry["refund_cents"]) + int(entry["late_fee_cents"])
        )
        room_days_by.setdefault(code, {})[(str(entry["room"]), str(entry["session_date"]))] = int(
            entry["capacity"]
        )
    rows: list[dict[str, object]] = []
    for code in sorted(figures_by):
        figures = figures_by[code]
        room_days = room_days_by[code]
        capacity = sum(room_days.values())
        rows.append(
            {
                "group": code,
                **figures,
                "room_days": len(room_days),
                "capacity_places": capacity,
                "fill_bps": cc.bps(figures["live"], capacity),
                "discount_bps": cc.bps(figures["discount_cents"], figures["price_cents"]),
                "net_per_place_cents": cc.per_unit(figures["net_cents"], capacity),
                "net_per_enrolment_cents": cc.per_unit(figures["net_cents"], figures["enrolments"]),
            }
        )
    totals = cc.row_totals(
        rows, ("enrolments", "live", "cancelled", "capacity_places", "net_cents")
    )
    totals["fill_bps"] = cc.bps(totals["live"], totals["capacity_places"])
    attention = sum(1 for row in rows if cc.num(row, "live") > cc.num(row, "capacity_places"))
    return cc.window_payload(rows, totals, attention, from_on=start, to_on=end)
