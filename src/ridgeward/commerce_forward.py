"""Commerce forward reports: pipeline, lead time, and summary.

Where exposure states obligations on an anchor date, these
leaves state shape over time: booked revenue by service
month, how far ahead guests book, and one summary that rolls
the commerce attention counts into a single answer.
"""

from __future__ import annotations

import sqlite3

from ridgeward import commerce_common as cc
from ridgeward import validation

# Booked pipeline sources: area, service month, bookings,
# total, and paid where a ledger exists. Live statuses only;
# a cancelled booking is not pipeline however far out it sits.
_PIPELINE_SOURCES: tuple[tuple[str, str], ...] = (
    (
        "lodge",
        "SELECT substr(check_in_on, 1, 7) AS month, COUNT(*) AS bookings, "
        "SUM(room_total_cents) AS total_cents, SUM(deposit_paid_cents) AS paid_cents "
        "FROM lodge_reservations WHERE status IN ('held', 'confirmed', 'checked_in') "
        "AND check_in_on >= ? GROUP BY month",
    ),
    (
        "banquet",
        "SELECT substr(b.starts_at, 1, 7) AS month, COUNT(*) AS bookings, "
        "SUM(b.total_cents) AS total_cents, "
        "SUM((SELECT COALESCE(SUM(pay.amount_cents), 0) FROM banquet_payments pay "
        "WHERE pay.booking_id = b.id)) AS paid_cents FROM banquet_bookings b "
        "WHERE b.status IN ('enquiry', 'confirmed') AND date(b.starts_at) >= ? "
        "GROUP BY month",
    ),
    (
        "spa",
        "SELECT substr(starts_at, 1, 7) AS month, COUNT(*) AS bookings, "
        "SUM(total_cents) AS total_cents, 0 AS paid_cents FROM spa_bookings "
        "WHERE status IN ('booked', 'confirmed') AND date(starts_at) >= ? GROUP BY month",
    ),
    (
        "school",
        "SELECT substr(starts_at, 1, 7) AS month, COUNT(*) AS bookings, "
        "SUM(total_cents) AS total_cents, 0 AS paid_cents FROM lesson_bookings "
        "WHERE status IN ('booked', 'confirmed') AND date(starts_at) >= ? GROUP BY month",
    ),
    (
        "tours",
        "SELECT substr(t.starts_at, 1, 7) AS month, COUNT(*) AS bookings, "
        "SUM(b.total_cents) AS total_cents, 0 AS paid_cents FROM tour_bookings b "
        "JOIN tour_departures t ON t.id = b.departure_id "
        "WHERE b.status = 'booked' AND date(t.starts_at) >= ? GROUP BY month",
    ),
    (
        "kids",
        "SELECT substr(session_date, 1, 7) AS month, COUNT(*) AS bookings, "
        "SUM(total_cents) AS total_cents, 0 AS paid_cents FROM kids_enrolments "
        "WHERE status = 'enrolled' AND session_date >= ? GROUP BY month",
    ),
)


def pipeline(
    conn: sqlite3.Connection,
    *,
    as_of: str | None = None,
    months: int = 6,
) -> dict[str, object]:
    """Booked future revenue by service month and area.

    The horizon runs a stated number of calendar months from
    the anchor month; months with nothing booked still state
    zero so a gap in the pipeline is visible. Paid figures
    exist only where a ledger does (lodge, banquet); other
    areas state totals with paid zero, labelled by the same
    convention deposit exposure uses.
    """

    anchor = cc.as_of_day(as_of)
    horizon = validation.require_int(months, "months", minimum=1, maximum=24)
    month_keys: list[str] = []
    year, month = anchor.year, anchor.month
    for _ in range(horizon):
        month_keys.append(f"{year:04d}-{month:02d}")
        month += 1
        if month > 12:
            year, month = year + 1, 1
    wanted = set(month_keys)
    rows: list[dict[str, object]] = []
    for area, sql in _PIPELINE_SOURCES:
        for found in cc.query(conn, sql, (cc.day_text(anchor),)):
            if str(found["month"]) not in wanted:
                continue
            total = int(found["total_cents"])
            paid = int(found["paid_cents"])
            rows.append(
                {
                    "month": str(found["month"]),
                    "area": area,
                    "bookings": int(found["bookings"]),
                    "total_cents": total,
                    "paid_cents": paid,
                    "balance_cents": total - paid,
                    "coverage_bps": cc.bps(paid, total),
                }
            )
    rows.sort(key=lambda row: (str(row["month"]), str(row["area"])))
    month_totals = []
    for key in month_keys:
        month_rows = [row for row in rows if row["month"] == key]
        month_totals.append(
            {
                "month": key,
                "bookings": sum(cc.num(row, "bookings") for row in month_rows),
                "total_cents": sum(cc.num(row, "total_cents") for row in month_rows),
                "paid_cents": sum(cc.num(row, "paid_cents") for row in month_rows),
                "balance_cents": sum(cc.num(row, "balance_cents") for row in month_rows),
            }
        )
    return {
        "as_of": cc.day_text(anchor),
        "months": horizon,
        "rows": rows,
        "month_totals": month_totals,
        "totals": {
            "bookings": sum(cc.num(row, "bookings") for row in rows),
            "total_cents": sum(cc.num(row, "total_cents") for row in rows),
            "paid_cents": sum(cc.num(row, "paid_cents") for row in rows),
            "balance_cents": sum(cc.num(row, "balance_cents") for row in rows),
        },
        "attention": sum(
            1 for entry in month_totals if cc.num(entry, "total_cents") == 0
        ),
    }


# Lead sources: area, then (booked_day, service_day) rows.
# Ticketing leads from sale to first validity and events
# from entry to start; the rest from record creation, which
# is when the booking entered the system.
_LEAD_SOURCES: tuple[tuple[str, str], ...] = (
    (
        "ticketing",
        "SELECT sold_on AS booked, valid_from AS service FROM ticket_sales s "
        "JOIN ticket_passes p ON p.id = s.pass_id",
    ),
    (
        "dining",
        "SELECT date(created_at) AS booked, date(starts_at) AS service "
        "FROM dining_reservations",
    ),
    (
        "lodge",
        "SELECT date(created_at) AS booked, check_in_on AS service "
        "FROM lodge_reservations",
    ),
    (
        "banquet",
        "SELECT date(created_at) AS booked, date(starts_at) AS service "
        "FROM banquet_bookings",
    ),
    (
        "spa",
        "SELECT date(created_at) AS booked, date(starts_at) AS service FROM spa_bookings",
    ),
    (
        "school",
        "SELECT date(created_at) AS booked, date(starts_at) AS service "
        "FROM lesson_bookings",
    ),
    (
        "tours",
        "SELECT date(b.created_at) AS booked, date(t.starts_at) AS service "
        "FROM tour_bookings b JOIN tour_departures t ON t.id = b.departure_id",
    ),
    (
        "events",
        "SELECT en.entered_on AS booked, date(e.starts_at) AS service "
        "FROM event_entries en JOIN events e ON e.id = en.event_id",
    ),
    (
        "kids",
        "SELECT date(created_at) AS booked, session_date AS service "
        "FROM kids_enrolments",
    ),
)


def lead_time(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """How far ahead guests book, per area, in exact days.

    Lead is service day less booked day; a same-day booking
    is zero and a backdated record states negative rather
    than being clipped into respectability. Buckets run
    same-day, 1-7, 8-30, 31-90, and 91-plus days, with mean
    and median stated in tenths beside the extremes.
    """
    from ridgeward import timeutil
    from ridgeward.vocab_commerce import LEAD_BUCKETS

    start, end = cc.window(from_on, to_on)
    rows: list[dict[str, object]] = []
    for area, sql in _LEAD_SOURCES:
        leads: list[int] = []
        for found in cc.query(conn, sql):
            service = str(found["service"])
            if (start and service < start) or (end and service > end):
                continue
            booked_day = timeutil.parse_stored_date(str(found["booked"]))
            leads.append((timeutil.parse_stored_date(service) - booked_day).days)
        buckets = cc.blank_buckets(LEAD_BUCKETS)
        for lead in leads:
            label = cc.lead_bucket(lead)
            buckets[label]["count"] += 1
            buckets[label]["cents"] += lead
        ordered = sorted(leads)
        median_x10 = 0
        if ordered:
            middle = len(ordered) // 2
            if len(ordered) % 2:
                median_x10 = ordered[middle] * 10
            else:
                median_x10 = (ordered[middle - 1] + ordered[middle]) * 5
        rows.append(
            {
                "area": area,
                "bookings": len(leads),
                "average_lead_days_x10": cc.average_x10(sum(leads), len(leads)),
                "median_lead_days_x10": median_x10,
                "min_lead_days": min(leads) if leads else 0,
                "max_lead_days": max(leads) if leads else 0,
                "same_day_bps": cc.bps(
                    sum(1 for lead in leads if lead <= 0), len(leads)
                ),
                "buckets": [
                    {"bucket": label, "count": figures["count"]}
                    for label, figures in buckets.items()
                ],
            }
        )
    return {
        "from_on": start,
        "to_on": end,
        "rows": rows,
        "totals": {
            "bookings": sum(cc.num(row, "bookings") for row in rows),
            "areas_with_bookings": sum(1 for row in rows if cc.num(row, "bookings")),
        },
        "attention": sum(
            1 for row in rows if cc.num(row, "bookings") and cc.num(row, "min_lead_days") < 0
        ),
    }


def summary(
    conn: sqlite3.Connection,
    *,
    as_of: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """One commerce answer: window net and every open obligation.

    The window defaults to the anchor's calendar month.
    Reconciliation net, refund ageing, deposit shortfall,
    receivables, unused value near expiry, loyalty liability,
    and the six-month pipeline state side by side, each from
    its own leaf's derivation, with attention summed so the
    summary exits 1 whenever any part of it would.
    """
    import calendar

    from ridgeward import commerce_exposure, commerce_loyalty, commerce_revenue

    anchor = cc.as_of_day(as_of)
    if from_on or to_on:
        start, end = cc.window(from_on, to_on)
    else:
        last_day = calendar.monthrange(anchor.year, anchor.month)[1]
        start = f"{anchor.year:04d}-{anchor.month:02d}-01"
        end = f"{anchor.year:04d}-{anchor.month:02d}-{last_day:02d}"
    day = cc.day_text(anchor)
    reconciled = commerce_revenue.reconciliation(conn, from_on=start, to_on=end)
    refunds = commerce_revenue.refund_ageing(conn, as_of=day)
    deposits = commerce_exposure.deposit_exposure(conn, as_of=day)
    receivables = commerce_exposure.receivables_ageing(conn, as_of=day)
    unused = commerce_exposure.unused_value(conn, as_of=day)
    booked = pipeline(conn, as_of=day, months=6)
    loyalty = commerce_loyalty.loyalty_movement(
        conn, from_on=start, to_on=end
    ) if start and end else {}
    parts = {
        "reconciliation_attention": cc.num(reconciled, "attention"),
        "refund_ageing_attention": cc.num(refunds, "attention"),
        "deposit_attention": cc.num(deposits, "attention"),
        "receivables_attention": cc.num(receivables, "attention"),
        "unused_value_attention": cc.num(unused, "attention"),
        "pipeline_attention": cc.num(booked, "attention"),
        "loyalty_attention": cc.num(loyalty, "attention") if loyalty else 0,
    }
    return {
        "as_of": day,
        "from_on": start,
        "to_on": end,
        "net_cents": cc.num(cc.totals_of(reconciled), "net_cents"),
        "stated_cents": cc.num(cc.totals_of(reconciled), "stated_cents"),
        "refund_cents": cc.num(cc.totals_of(reconciled), "refund_cents"),
        "areas": reconciled["rows"],
        "deposit_shortfall_cents": cc.num(
            cc.totals_of(deposits), "deposit_shortfall_cents"
        ),
        "receivables_cents": cc.num(cc.totals_of(receivables), "balance_cents"),
        "unused_value_cents": cc.num(cc.totals_of(unused), "value_cents"),
        "expiring_value_cents": cc.num(cc.totals_of(unused), "expiring_value_cents"),
        "loyalty_liability_cents": (
            cc.num(loyalty, "closing_liability_cents") if loyalty else 0
        ),
        "pipeline_total_cents": cc.num(cc.totals_of(booked), "total_cents"),
        "pipeline_balance_cents": cc.num(cc.totals_of(booked), "balance_cents"),
        **parts,
        "attention": sum(parts.values()),
    }
