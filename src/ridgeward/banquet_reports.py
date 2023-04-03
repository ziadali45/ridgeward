"""Banquet reports: summary, revenue, pipeline.

Every figure is an exact integer -- cents, guests, bookings,
milestones -- from batch aggregate queries, never a per-row
lookup. Revenue is stated rental, package, menu, total, paid,
refund, fee, and net (the total, or the fee kept on a
cancellation) so a cancelled season reconciles to the cent
instead of vanishing. The pipeline prices what is still live:
enquiries and confirmed events with their balances, deposit
shortfalls, missing coordinators, staffing short of ratio,
and overdue milestones.

Problem reports answer negative: a summary with overdue
milestones, enquiries without a coordinator, or spaces in
maintenance; a revenue window that refunded anything; and a
pipeline holding any shortfall, gap, or overdue step all
exit 1.
"""

from __future__ import annotations

import sqlite3

from ridgeward import timeutil, validation
from ridgeward.banquet_common import (
    deposit_schedule,
    required_staffing,
)
from ridgeward.dining_common import (
    as_of_date,
    day_summary,
    ratio_round,
    status_counts,
    window_bounds,
)
from ridgeward.ticketing_common import num
from ridgeward.vocab_banquet import BOOKING_STATUSES, REVENUE_GROUPINGS, SPACE_STATUSES

_SUMMARY_SQL = (
    "WITH d AS (SELECT ? AS day) SELECT "
    "(SELECT COUNT(*) FROM banquet_spaces WHERE status = 'open') AS spaces_open, "
    "(SELECT COUNT(*) FROM banquet_spaces WHERE status = 'maintenance') "
    "AS spaces_maintenance, "
    "(SELECT COUNT(*) FROM banquet_packages WHERE status = 'active') "
    "AS packages_active, "
    "(SELECT COUNT(*) FROM banquet_coordinators WHERE status = 'active') "
    "AS coordinators_active, "
    "(SELECT COUNT(*) FROM banquet_bookings b, d WHERE date(b.starts_at) = d.day) "
    "AS bookings_on_day, "
    "(SELECT COALESCE(SUM(b.guests), 0) FROM banquet_bookings b, d "
    "WHERE date(b.starts_at) = d.day AND b.status IN ('enquiry', 'confirmed')) "
    "AS live_guests_on_day, "
    "(SELECT COALESCE(SUM(b.total_cents), 0) FROM banquet_bookings b, d "
    "WHERE date(b.starts_at) = d.day AND b.status != 'cancelled') "
    "AS booked_cents_on_day, "
    "(SELECT COALESCE(SUM(pay.amount_cents), 0) FROM banquet_payments pay, d "
    "WHERE pay.paid_on = d.day) AS payments_cents_on_day, "
    "(SELECT COUNT(*) FROM banquet_bookings WHERE status = 'enquiry') AS enquiries, "
    "(SELECT COUNT(*) FROM banquet_bookings WHERE status = 'confirmed') AS confirmed, "
    "(SELECT COUNT(*) FROM banquet_bookings WHERE status = 'enquiry' "
    "AND coordinator_id IS NULL) AS enquiries_without_coordinator, "
    "(SELECT COALESCE(SUM(b.total_cents), 0) FROM banquet_bookings b "
    "WHERE b.status IN ('enquiry', 'confirmed')) AS pipeline_cents, "
    "(SELECT COUNT(*) FROM banquet_milestones ms "
    "JOIN banquet_bookings b ON b.id = ms.booking_id, d "
    "WHERE ms.completed_at IS NULL AND ms.due_on < d.day "
    "AND b.status IN ('enquiry', 'confirmed')) AS milestones_overdue, "
    "(SELECT COUNT(*) FROM banquet_bookings WHERE invoice_status = 'settled') "
    "AS invoices_settled, "
    "(SELECT COALESCE(SUM(fee_cents), 0) FROM banquet_vendors v "
    "JOIN banquet_bookings b ON b.id = v.booking_id "
    "WHERE b.status IN ('enquiry', 'confirmed')) AS vendor_fees_cents"
)
_SUMMARY_FIELDS_TEXT = (
    "spaces_open spaces_maintenance packages_active coordinators_active "
    "bookings_on_day live_guests_on_day booked_cents_on_day "
    "payments_cents_on_day enquiries confirmed enquiries_without_coordinator "
    "pipeline_cents milestones_overdue invoices_settled vendor_fees_cents"
)
_MONEY_FIELDS_TEXT = (
    "rental_cents package_cents menu_cents total_cents paid_cents refund_cents fee_cents net_cents"
)
_MONEY_FIELDS: tuple[str, ...] = tuple(_MONEY_FIELDS_TEXT.split())


def summary(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    report, day_text = day_summary(conn, as_of, _SUMMARY_SQL, _SUMMARY_FIELDS_TEXT)
    report["spaces_by_status"] = status_counts(
        conn,
        "SELECT status, COUNT(*) AS n FROM banquet_spaces WHERE ? IS NOT NULL GROUP BY status",
        day_text,
        SPACE_STATUSES,
    )
    report["bookings_by_status_on_day"] = status_counts(
        conn,
        "SELECT status, COUNT(*) AS n FROM banquet_bookings "
        "WHERE date(starts_at) = ? GROUP BY status",
        day_text,
        BOOKING_STATUSES,
    )
    report["attention"] = (
        num(report, "milestones_overdue")
        + num(report, "enquiries_without_coordinator")
        + num(report, "spaces_maintenance")
    )
    return report


def revenue(
    conn: sqlite3.Connection,
    *,
    grouping: str = "space",
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Booking revenue by space, package, kind, or month.

    Every booking starting in the window counts, cancelled
    included, with refunds and fees shown rather than netted
    away; net is the total, or the fee kept on a cancellation.
    Payments received in the window ride in the totals beside
    the booking money they settle.
    """
    grouping = validation.require_choice(grouping, "by", REVENUE_GROUPINGS)
    start, end = window_bounds(from_on, to_on)
    group_sql = {
        "space": "s.code",
        "package": "p.code",
        "kind": "b.kind",
        "month": "substr(b.starts_at, 1, 7)",
    }[grouping]
    rows = conn.execute(
        f"SELECT {group_sql} AS grp, COUNT(*) AS bookings, "
        "COALESCE(SUM(b.guests), 0) AS guests, "
        "COALESCE(SUM(b.rental_cents), 0) AS rental_cents, "
        "COALESCE(SUM(b.package_cents), 0) AS package_cents, "
        "COALESCE(SUM(b.menu_cents), 0) AS menu_cents, "
        "COALESCE(SUM(b.total_cents), 0) AS total_cents, "
        "COALESCE(SUM((SELECT COALESCE(SUM(pay.amount_cents), 0) "
        "FROM banquet_payments pay WHERE pay.booking_id = b.id)), 0) AS paid_cents, "
        "COALESCE(SUM(b.refund_cents), 0) AS refund_cents, "
        "COALESCE(SUM(b.cancellation_fee_cents), 0) AS fee_cents, "
        "COALESCE(SUM(CASE WHEN b.status = 'cancelled' "
        "THEN b.cancellation_fee_cents ELSE b.total_cents END), 0) AS net_cents "
        "FROM banquet_bookings b "
        "JOIN banquet_spaces s ON s.id = b.space_id "
        "JOIN banquet_packages p ON p.id = b.package_id "
        "WHERE (? IS NULL OR date(b.starts_at) >= ?) "
        "AND (? IS NULL OR date(b.starts_at) <= ?) "
        f"GROUP BY {group_sql} ORDER BY grp",
        (start, start, end, end),
    ).fetchall()
    totals = dict.fromkeys(("bookings", "guests", *_MONEY_FIELDS), 0)
    report_rows: list[dict[str, object]] = []
    for row in rows:
        figures = {field: int(row[field]) for field in totals}
        entry: dict[str, object] = {"group": str(row["grp"]), **figures}
        for field, value in figures.items():
            totals[field] += value
        guests = int(row["guests"])
        entry["net_per_guest_cents"] = ratio_round(int(row["net_cents"]), guests) if guests else 0
        entry["balance_cents"] = int(row["total_cents"]) - int(row["paid_cents"])
        report_rows.append(entry)
    payment_row = conn.execute(
        "SELECT COUNT(*) AS payments_received, "
        "COALESCE(SUM(amount_cents), 0) AS payments_cents "
        "FROM banquet_payments WHERE (? IS NULL OR paid_on >= ?) "
        "AND (? IS NULL OR paid_on <= ?)",
        (start, start, end, end),
    ).fetchone()
    return {
        "rows": report_rows,
        "by": grouping,
        "from_on": start,
        "to_on": end,
        "totals": {
            **totals,
            "balance_cents": totals["total_cents"] - totals["paid_cents"],
            "net_per_guest_cents": (
                ratio_round(totals["net_cents"], totals["guests"]) if totals["guests"] else 0
            ),
            "payments_received": int(payment_row["payments_received"]),
            "payments_cents": int(payment_row["payments_cents"]),
        },
        "refunds_total": totals["refund_cents"],
    }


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
    start, end = window_bounds(from_on, to_on)
    day_text = timeutil.format_date(as_of_date(as_of))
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
