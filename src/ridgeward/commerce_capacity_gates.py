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
