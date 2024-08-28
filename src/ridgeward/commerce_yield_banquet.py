"""Banquet pipeline conversion yield by event cohort.

Split from ``commerce_yield``, which keeps lodge yield
against available room-nights. Conversion is confirmed
plus completed over decided bookings, so a live enquiry
neither flatters nor sinks the rate, while enquiry share
and deposit coverage state how much pipeline is undecided.
"""

from __future__ import annotations

import sqlite3

from ridgeward import commerce_common as cc
from ridgeward import validation

_BANQUET_GROUPS = {"kind": "b.kind", "space": "s.code", "package": "p.code"}


_BANQUET_MONEY_FIELDS = ("guests", "total_cents", "live_total_cents", "live_paid_cents")


def banquet_conversion(
    conn: sqlite3.Connection, *, by: str = "kind", from_on: str | None = None,
    to_on: str | None = None
) -> dict[str, object]:
    """Banquet pipeline conversion by event cohort.

    Bookings whose event starts in the window, grouped by
    kind, space, or package. Conversion is confirmed plus
    completed over decided bookings (converted plus
    cancelled), so a live enquiry neither flatters nor sinks
    the rate; enquiry share and deposit coverage on live
    bookings state how much pipeline is still undecided and
    how much of it is actually paid for.
    """
    grouping = validation.require_choice(by, "by", tuple(_BANQUET_GROUPS))
    start, end = cc.window(from_on, to_on)
    found = cc.query(
        conn,
        f"SELECT {_BANQUET_GROUPS[grouping]} AS grp, COUNT(*) AS bookings, "
        "COALESCE(SUM(b.status = 'enquiry'), 0) AS enquiries, "
        "COALESCE(SUM(b.status = 'confirmed'), 0) AS confirmed, "
        "COALESCE(SUM(b.status = 'completed'), 0) AS completed, "
        "COALESCE(SUM(b.status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(b.guests), 0) AS guests, "
        "COALESCE(SUM(b.total_cents), 0) AS total_cents, "
        "COALESCE(SUM(CASE WHEN b.status IN ('enquiry', 'confirmed') "
        "THEN b.total_cents ELSE 0 END), 0) AS live_total_cents, "
        "COALESCE(SUM(CASE WHEN b.status IN ('enquiry', 'confirmed') THEN "
        "(SELECT COALESCE(SUM(pay.amount_cents), 0) FROM banquet_payments pay "
        "WHERE pay.booking_id = b.id) ELSE 0 END), 0) AS live_paid_cents "
        "FROM banquet_bookings b JOIN banquet_spaces s ON s.id = b.space_id "
        "JOIN banquet_packages p ON p.id = b.package_id "
        "WHERE (? IS NULL OR date(b.starts_at) >= ?) "
        "AND (? IS NULL OR date(b.starts_at) <= ?) "
        f"GROUP BY {_BANQUET_GROUPS[grouping]} ORDER BY grp",
        (start, start, end, end),
    )
    rows: list[dict[str, object]] = []
    for entry in found:
        figures = {
            field: int(entry[field])
            for field in (
                "bookings",
                "enquiries",
                "confirmed",
                "completed",
                "cancelled",
                *_BANQUET_MONEY_FIELDS,
            )
        }
        converted = figures["confirmed"] + figures["completed"]
        decided = converted + figures["cancelled"]
        rows.append(
            {
                "group": str(entry["grp"]),
                **figures,
                "converted": converted,
                "conversion_bps": cc.bps(converted, decided),
                "enquiry_bps": cc.bps(figures["enquiries"], figures["bookings"]),
                "average_guests_x10": cc.average_x10(figures["guests"], figures["bookings"]),
                "average_total_cents": cc.per_unit(figures["total_cents"], figures["bookings"]),
                "live_balance_cents": figures["live_total_cents"] - figures["live_paid_cents"],
                "deposit_coverage_bps": cc.bps(
                    figures["live_paid_cents"], figures["live_total_cents"]
                ),
            }
        )
    totals = cc.row_totals(
        rows, ("bookings", "enquiries", "converted", "cancelled", *_BANQUET_MONEY_FIELDS)
    )
    totals["conversion_bps"] = cc.bps(
        totals["converted"], totals["converted"] + totals["cancelled"]
    )
    totals["deposit_coverage_bps"] = cc.bps(totals["live_paid_cents"], totals["live_total_cents"])
    return cc.window_payload(
        rows,
        totals,
        cc.attention_over(rows, "enquiry_bps", 5000),
        by=grouping,
        from_on=start,
        to_on=end,
    )
