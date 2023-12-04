"""Commerce gate and classroom capacity: tickets, events, kids.

Split from ``commerce_capacity`` at the shelf/seat seam: dining
and retail capacity stay there, while these leaves divide by gate
scans, event seats, and classroom places. Each leaf keeps the
owning area's money definition and states its denominator.
"""

from __future__ import annotations

import sqlite3

from ridgeward import commerce_common as cc


def ticket_yield(
    conn: sqlite3.Connection,
    *,
    by: str = "channel",
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Net ticket yield per sale, by channel or product.

    Discount divides by list price, commission and refunds by
    paid cents, all on the sold-on cohort the ticket revenue
    report uses. Gate scans in the window ride in the totals:
    acceptance rate and duplicate share state whether the
    yield was actually admitted to the mountain.
    """
    from ridgeward import ticket_reports, validation

    grouping = validation.require_choice(by, "by", ("channel", "product"))
    start, end = cc.window(from_on, to_on)
    revenue = ticket_reports.revenue(conn, by=grouping, from_on=start, to_on=end)
    rows: list[dict[str, object]] = []
    for entry in cc.rows_of(revenue):
        rows.append(
            {
                "group": entry["group"],
                "sales": cc.num(entry, "sales"),
                "list_price_cents": cc.num(entry, "list_price_cents"),
                "discount_cents": cc.num(entry, "discount_cents"),
                "discount_bps": cc.bps(
                    cc.num(entry, "discount_cents"), cc.num(entry, "list_price_cents")
                ),
                "paid_cents": cc.num(entry, "paid_cents"),
                "commission_cents": cc.num(entry, "commission_cents"),
                "commission_bps": cc.bps(
                    cc.num(entry, "commission_cents"), cc.num(entry, "paid_cents")
                ),
                "refund_cents": cc.num(entry, "refund_cents"),
                "refund_bps": cc.bps(cc.num(entry, "refund_cents"), cc.num(entry, "paid_cents")),
                "net_cents": cc.num(entry, "net_cents"),
                "net_per_sale_cents": cc.per_unit(
                    cc.num(entry, "net_cents"), cc.num(entry, "sales")
                ),
                "yield_bps": cc.bps(cc.num(entry, "net_cents"), cc.num(entry, "list_price_cents")),
            }
        )
    scans = cc.query(
        conn,
        "SELECT COUNT(*) AS scans, COALESCE(SUM(result = 'accepted'), 0) AS accepted, "
        "COALESCE(SUM(result = 'refused'), 0) AS refused, "
        "COALESCE(SUM(duplicate), 0) AS duplicates, "
        "COALESCE(SUM(points_deducted), 0) AS points_deducted FROM ticket_scans "
        "WHERE (? IS NULL OR date(scanned_at) >= ?) AND (? IS NULL OR date(scanned_at) <= ?)",
        (start, start, end, end),
    )[0]
    scan_total = int(scans["scans"])
    totals = cc.row_totals(rows, ("sales", "list_price_cents", "paid_cents", "net_cents"))
    totals["yield_bps"] = cc.bps(totals["net_cents"], totals["list_price_cents"])
    totals["scans"] = scan_total
    totals["accepted"] = int(scans["accepted"])
    totals["refused"] = int(scans["refused"])
    totals["duplicates"] = int(scans["duplicates"])
    totals["points_deducted"] = int(scans["points_deducted"])
    totals["acceptance_bps"] = cc.bps(int(scans["accepted"]), scan_total)
    totals["net_per_scan_cents"] = cc.per_unit(totals["net_cents"], int(scans["accepted"]))
    return cc.window_payload(
        rows, totals, int(scans["refused"]), by=grouping, from_on=start, to_on=end
    )


def event_fill(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Capacity fill and fee collection per event.

    Confirmed entries are entered plus checked in; fill
    divides them by stated capacity. Collection is fees paid
    over fees due across every entry, refunds stated beside
    net so a withdrawn field cannot look collected. A
    waitlist beside unfilled capacity, or fill past capacity,
    is the attention count.
    """
    start, end = cc.window(from_on, to_on)
    found = cc.query(
        conn,
        "SELECT e.code AS grp, e.kind, e.capacity, e.status, "
        "COALESCE(en.entries, 0) AS entries, COALESCE(en.confirmed, 0) AS confirmed, "
        "COALESCE(en.checked_in, 0) AS checked_in, "
        "COALESCE(en.waitlisted, 0) AS waitlisted, "
        "COALESCE(en.withdrawn, 0) AS withdrawn, "
        "COALESCE(en.fee_due_cents, 0) AS fee_due_cents, "
        "COALESCE(en.fee_paid_cents, 0) AS fee_paid_cents, "
        "COALESCE(en.fee_refunded_cents, 0) AS fee_refunded_cents "
        "FROM events e LEFT JOIN ("
        "SELECT event_id, COUNT(*) AS entries, "
        "SUM(status IN ('entered', 'checked_in')) AS confirmed, "
        "SUM(status = 'checked_in') AS checked_in, "
        "SUM(status = 'waitlisted') AS waitlisted, "
        "SUM(status IN ('withdrawn', 'refunded')) AS withdrawn, "
        "SUM(fee_due_cents) AS fee_due_cents, SUM(fee_paid_cents) AS fee_paid_cents, "
        "SUM(fee_refunded_cents) AS fee_refunded_cents "
        "FROM event_entries GROUP BY event_id) en ON en.event_id = e.id "
        "WHERE (? IS NULL OR date(e.starts_at) >= ?) "
        "AND (? IS NULL OR date(e.starts_at) <= ?) ORDER BY e.starts_at, e.code",
        (start, start, end, end),
    )
    rows: list[dict[str, object]] = []
    for entry in found:
        capacity = int(entry["capacity"])
        confirmed = int(entry["confirmed"])
        paid = int(entry["fee_paid_cents"])
        refunded = int(entry["fee_refunded_cents"])
        rows.append(
            {
                "group": str(entry["grp"]),
                "kind": str(entry["kind"]),
                "status": str(entry["status"]),
                "capacity": capacity,
                "entries": int(entry["entries"]),
                "confirmed": confirmed,
                "checked_in": int(entry["checked_in"]),
                "waitlisted": int(entry["waitlisted"]),
                "withdrawn": int(entry["withdrawn"]),
                "fill_bps": cc.bps(confirmed, capacity),
                "seats_left": capacity - confirmed,
                "fee_due_cents": int(entry["fee_due_cents"]),
                "fee_paid_cents": paid,
                "fee_refunded_cents": refunded,
                "net_cents": paid - refunded,
                "collection_bps": cc.bps(paid, int(entry["fee_due_cents"])),
                "checkin_bps": cc.bps(int(entry["checked_in"]), confirmed),
                "net_per_capacity_cents": cc.per_unit(paid - refunded, capacity),
            }
        )
    totals = cc.row_totals(
        rows,
        (
            "capacity",
            "entries",
            "confirmed",
            "checked_in",
            "waitlisted",
            "fee_due_cents",
            "fee_paid_cents",
            "fee_refunded_cents",
            "net_cents",
        ),
    )
    totals["fill_bps"] = cc.bps(totals["confirmed"], totals["capacity"])
    totals["collection_bps"] = cc.bps(totals["fee_paid_cents"], totals["fee_due_cents"])
    attention = sum(
        1
        for row in rows
        if cc.num(row, "confirmed") > cc.num(row, "capacity")
        or (cc.num(row, "waitlisted") > 0 and cc.num(row, "seats_left") > 0)
    )
    return cc.window_payload(rows, totals, attention, from_on=start, to_on=end)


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
