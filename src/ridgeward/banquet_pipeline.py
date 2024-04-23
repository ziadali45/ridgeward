"""Banquet pipeline report: what is still live, priced.

Split from banquet_reports: summary and revenue reconcile
what happened; the pipeline prices live bookings so a
season still to come has one exact figure.
"""

from __future__ import annotations

import sqlite3

from ridgeward.banquet_common import deposit_schedule, required_staffing
from ridgeward.dining_reports_common import dc, timeutil


def pipeline(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
    as_of: str | None = None,
) -> dict[str, object]:
    """Live bookings priced with every gap that blocks them.

    Enquiries and confirmed events starting in the window,
    grouped by status, with exact balances and the counts
    that make the report answer negative: deposit tranches
    still short, bookings without a coordinator, staffing
    short of ratio, and milestones overdue at ``as_of``.
    """
    start, end = dc.window_bounds(from_on, to_on)
    day_text = timeutil.format_date(dc.as_of_date(as_of))
    rows = conn.execute(
        "SELECT b.code, b.status, b.guests, b.total_cents, b.starts_at, "
        "b.coordinator_id, "
        "(SELECT COALESCE(SUM(pay.amount_cents), 0) FROM banquet_payments pay "
        "WHERE pay.booking_id = b.id) AS paid_cents, "
        "(SELECT COUNT(*) FROM banquet_milestones ms WHERE ms.booking_id = b.id "
        "AND ms.completed_at IS NULL AND ms.due_on < ?) AS overdue, "
        "st.servers, st.bartenders, st.chefs "
        "FROM banquet_bookings b "
        "LEFT JOIN banquet_staffing st ON st.booking_id = b.id "
        "WHERE b.status IN ('enquiry', 'confirmed') "
        "AND (? IS NULL OR date(b.starts_at) >= ?) "
        "AND (? IS NULL OR date(b.starts_at) <= ?) "
        "ORDER BY b.starts_at, b.code",
        (day_text, start, start, end, end),
    ).fetchall()
    groups: dict[str, dict[str, int]] = {
        status: dict.fromkeys(
            (
                "bookings",
                "guests",
                "total_cents",
                "paid_cents",
                "balance_cents",
                "deposit_shortfalls",
                "without_coordinator",
                "understaffed",
                "milestones_overdue",
            ),
            0,
        )
        for status in ("enquiry", "confirmed")
    }
    for row in rows:
        group = groups[str(row["status"])]
        guests = int(row["guests"])
        total = int(row["total_cents"])
        paid = int(row["paid_cents"])
        group["bookings"] += 1
        group["guests"] += guests
        group["total_cents"] += total
        group["paid_cents"] += paid
        group["balance_cents"] += total - paid
        starts = timeutil.parse_stored_datetime(str(row["starts_at"]))
        if paid < int(str(deposit_schedule(total, starts)[0]["amount_cents"])):
            group["deposit_shortfalls"] += 1
        if row["coordinator_id"] is None:
            group["without_coordinator"] += 1
        required = required_staffing(guests)
        planned = {
            role: int(row[role]) if row[role] is not None else 0
            for role in ("servers", "bartenders", "chefs")
        }
        if any(planned[role] < required[role] for role in required):
            group["understaffed"] += 1
        group["milestones_overdue"] += int(row["overdue"])
    totals = {
        field: sum(group[field] for group in groups.values())
        for field in next(iter(groups.values()))
    }
    attention = (
        totals["deposit_shortfalls"]
        + totals["without_coordinator"]
        + totals["understaffed"]
        + totals["milestones_overdue"]
    )
    return {
        "from_on": start,
        "to_on": end,
        "as_of": day_text,
        "rows": [{"status": status, **groups[status]} for status in ("enquiry", "confirmed")],
        "totals": totals,
        "attention": attention,
    }
