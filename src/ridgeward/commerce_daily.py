"""Commerce daily series: net cents per day across every area.

Split from ``commerce_cohorts_money``: each area's own day
grouping where it has one, direct cohort SQL where it does
not, weekends split out. Payment mix stays there.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import timedelta

from ridgeward import commerce_areas as areas
from ridgeward import commerce_common as cc
from ridgeward import records, timeutil
from ridgeward.errors import ValidationError
from ridgeward.vocab_commerce import AREAS

# Daily net by area: each area's own day grouping where it
# has one, direct cohort SQL where it does not (banquet
# groups by month, rentals ride inside school). The net
# definitions match the reconciliation exactly, so a daily
# series over a window sums to the reconciliation net for
# every area except ticketing refunds, which the ticket day
# grouping lands on the refund day rather than the sale day.
_DAILY_ASKS: tuple[
    tuple[str, Callable[[sqlite3.Connection, str | None, str | None], dict[str, object]], str],
    ...,
] = (
    (
        "ticketing",
        areas.revenue_leaf(areas.ticket_reports.revenue, by="day"),
        "net_cents",
    ),
    (
        "retail",
        areas.revenue_leaf(areas.retail_reports.revenue, by="day"),
        "net_total_cents",
    ),
    (
        "dining",
        areas.revenue_leaf(areas.dining_reports.revenue, by="day"),
        "total_cents",
    ),
    (
        "lodge",
        areas.revenue_leaf(areas.lodge_revenue.revenue, grouping="day"),
        "net_cents",
    ),
    (
        "spa",
        areas.revenue_leaf(areas.spa_reports.revenue, grouping="day"),
        "net_cents",
    ),
    (
        "school",
        areas.revenue_leaf(areas.school_reports.revenue, group_by="day"),
        "net_cents",
    ),
    (
        "tours",
        areas.revenue_leaf(areas.tour_reports.revenue, grouping="day"),
        "net_cents",
    ),
    (
        "parking",
        areas.revenue_leaf(areas.parking_revenue.revenue, by="day"),
        "net_cents",
    ),
    (
        "events",
        areas.revenue_leaf(areas.event_reports.revenue, by="day"),
        "net_cents",
    ),
    (
        "kids",
        areas.revenue_leaf(areas.kids_revenue.revenue, grouping="day"),
        "net_cents",
    ),
)


_DAILY_SQL: tuple[tuple[str, str], ...] = (
    (
        "banquet",
        "SELECT date(starts_at) AS day, COALESCE(SUM(CASE WHEN status = 'cancelled' "
        "THEN cancellation_fee_cents ELSE total_cents END), 0) AS cents "
        "FROM banquet_bookings WHERE (? IS NULL OR date(starts_at) >= ?) "
        "AND (? IS NULL OR date(starts_at) <= ?) GROUP BY day",
    ),
    (
        "rentals",
        "SELECT date(in_at) AS day, COALESCE(SUM(total_cents), 0) AS cents "
        "FROM rentals WHERE status = 'returned' AND in_at IS NOT NULL "
        "AND (? IS NULL OR date(in_at) >= ?) AND (? IS NULL OR date(in_at) <= ?) "
        "GROUP BY day",
    ),
)


def daily_series(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Net cents per day across every area, weekends split out.

    With both window ends stated every day in the window is
    stated, zero days included, up to a 731-day span; without
    them only days with activity appear. Best and worst days,
    the average per stated day, and weekend versus weekday
    net are exact integers over the same rows.
    """
    start, end = cc.window(from_on, to_on)
    per_day: dict[str, dict[str, int]] = {}
    for area, ask, net_field in _DAILY_ASKS:
        payload = ask(conn, start, end)
        for entry in records.dict_list(payload["rows"], "rows"):
            day = str(entry.get("group") or entry.get("day"))
            per_day.setdefault(day, dict.fromkeys(AREAS, 0))[area] += cc.num(entry, net_field)
    for area, sql in _DAILY_SQL:
        for found in cc.query(conn, sql, (start, start, end, end)):
            day = str(found["day"])
            per_day.setdefault(day, dict.fromkeys(AREAS, 0))[area] += int(found["cents"])
    if start and end:
        first = timeutil.parse_stored_date(start)
        span = (timeutil.parse_stored_date(end) - first).days + 1
        if span > 731:
            raise ValidationError(
                "daily series window must not exceed 731 days", code="window_too_wide"
            )
        for offset in range(span):
            per_day.setdefault(cc.day_text(first + timedelta(days=offset)), dict.fromkeys(AREAS, 0))
    rows: list[dict[str, object]] = []
    weekend_net = 0
    weekday_net = 0
    for day in sorted(per_day):
        areas = per_day[day]
        total = sum(areas.values())
        if timeutil.parse_stored_date(day).weekday() >= 5:
            weekend_net += total
        else:
            weekday_net += total
        rows.append({"date": day, "areas": areas, "net_cents": total})
    total_net = weekend_net + weekday_net
    best = max(rows, key=lambda row: cc.num(row, "net_cents"), default=None)
    worst = min(rows, key=lambda row: cc.num(row, "net_cents"), default=None)
    totals = {
        "days": len(rows),
        "net_cents": total_net,
        "average_day_cents": cc.per_unit(total_net, len(rows)),
        "weekend_net_cents": weekend_net,
        "weekday_net_cents": weekday_net,
        "weekend_bps": cc.bps(weekend_net, total_net),
        "best_day": best["date"] if best else None,
        "best_day_cents": cc.num(best, "net_cents") if best else 0,
        "worst_day": worst["date"] if worst else None,
        "worst_day_cents": cc.num(worst, "net_cents") if worst else 0,
    }
    attention = sum(1 for row in rows if cc.num(row, "net_cents") < 0)
    return cc.window_payload(rows, totals, attention, from_on=start, to_on=end)
