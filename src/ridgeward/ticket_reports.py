"""Ticketing reports: summary, revenue, gates, expiry, liability.

Every figure is an exact integer (cents, points, scans) from batch
aggregate queries, never a per-row lookup. Revenue nets out
discounts, partner commission, refunds, and commission clawback;
grouped by day, a refund lands on the day it was paid, while
grouped by product or channel it stays with its sale. Problem
reports (a summary with refusals or stale passes, a gate report
with refusals, passes about to expire) answer negative so the
desk sees them in the exit code.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import snowmaking_common, terrain_common, timeutil, validation
from ridgeward import ticketing_common as tc
from ridgeward import vocab_ticketing as vocab

_SUMMARY_SQL = (
    "WITH d AS (SELECT ? AS day, ? AS horizon) SELECT "
    "(SELECT COUNT(*) FROM ticket_products WHERE status = 'active') AS products_active, "
    "(SELECT COUNT(*) FROM ticket_products WHERE status = 'retired') AS products_retired, "
    "(SELECT COUNT(*) FROM ticket_gates WHERE status = 'open') AS gates_open, "
    "(SELECT COUNT(*) FROM ticket_gates WHERE status = 'closed') AS gates_closed, "
    "(SELECT COUNT(*) FROM ticket_passes) AS passes_total, "
    "(SELECT COUNT(*) FROM ticket_passes, d WHERE status = 'active' "
    "AND valid_from <= d.day AND valid_until >= d.day) AS active_passes, "
    "(SELECT COUNT(*) FROM ticket_passes, d WHERE status = 'active' "
    "AND valid_until < d.day) AS stale_active_passes, "
    "(SELECT COUNT(*) FROM ticket_sales, d WHERE sold_on = d.day) AS sales_today, "
    "(SELECT COALESCE(SUM(paid_cents), 0) FROM ticket_sales, d "
    "WHERE sold_on = d.day) AS sales_today_cents, "
    "(SELECT COALESCE(SUM(refund_cents), 0) FROM ticket_sales, d "
    "WHERE refunded_on = d.day) AS refunds_today_cents, "
    "(SELECT COUNT(*) FROM ticket_scans, d "
    "WHERE date(scanned_at) = d.day) AS scans_today, "
    "(SELECT COUNT(*) FROM ticket_scans, d WHERE date(scanned_at) = d.day "
    "AND result = 'accepted') AS accepted_today, "
    "(SELECT COUNT(*) FROM ticket_scans, d WHERE date(scanned_at) = d.day "
    "AND result = 'refused') AS refusals_today, "
    "(SELECT COUNT(*) FROM ticket_scans, d WHERE date(scanned_at) = d.day "
    "AND duplicate = 1) AS duplicate_scans_today, "
    "(SELECT COALESCE(SUM(points_balance), 0) FROM ticket_passes, d "
    "WHERE status IN ('active', 'suspended') AND valid_until >= d.day "
    "AND points_balance IS NOT NULL) AS points_liability_points, "
    "(SELECT COUNT(*) FROM ticket_passes, d WHERE status = 'active' "
    "AND valid_until >= d.day AND valid_until <= d.horizon) "
    "AS expiring_within_7_days"
)
_SUMMARY_FIELDS_TEXT = (
    "products_active products_retired gates_open gates_closed passes_total active_passes "
    "stale_active_passes sales_today sales_today_cents refunds_today_cents scans_today "
    "accepted_today refusals_today duplicate_scans_today points_liability_points "
    "expiring_within_7_days"
)
_REVENUE_KEYS = {"product": "p.code", "channel": "s.channel"}
_MONEY_FIELDS_TEXT = (
    "list_price_cents discount_cents paid_cents commission_cents refund_cents "
    "commission_clawback_cents"
)
_MONEY_FIELDS: tuple[str, ...] = tuple(_MONEY_FIELDS_TEXT.split())


def summary(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    day = terrain_common.as_of_date(as_of)
    horizon = day + timedelta(days=7)
    row = conn.execute(
        _SUMMARY_SQL, (timeutil.format_date(day), timeutil.format_date(horizon))
    ).fetchone()
    report: dict[str, object] = {"as_of": timeutil.format_date(day)}
    for field in _SUMMARY_FIELDS_TEXT.split():
        report[field] = int(row[field])
    by_status = dict.fromkeys(vocab.PASS_STATUSES, 0)
    for status_row in conn.execute(
        "SELECT status, COUNT(*) AS n FROM ticket_passes GROUP BY status"
    ).fetchall():
        by_status[str(status_row["status"])] = int(status_row["n"])
    report["passes_by_status"] = by_status
    report["attention"] = int(row["refusals_today"]) + int(row["stale_active_passes"])
    return report


def _blank_money() -> dict[str, int]:
    return {"sales": 0, **dict.fromkeys(_MONEY_FIELDS, 0)}


def _finish_money(bucket: dict[str, int]) -> dict[str, int]:
    bucket["net_cents"] = (
        bucket["paid_cents"]
        - bucket["commission_cents"]
        - bucket["refund_cents"]
        + bucket["commission_clawback_cents"]
    )
    return bucket


def _revenue_by_sale(
    conn: sqlite3.Connection, grouping: str, start: str | None, end: str | None
) -> list[dict[str, object]]:
    key_sql = _REVENUE_KEYS[grouping]
    rows = conn.execute(
        f"SELECT {key_sql} AS grp, COUNT(*) AS sales, "
        "SUM(s.list_price_cents) AS list_price_cents, "
        "SUM(s.discount_cents) AS discount_cents, SUM(s.paid_cents) AS paid_cents, "
        "SUM(s.commission_cents) AS commission_cents, "
        "SUM(s.refund_cents) AS refund_cents, "
        "SUM(s.commission_clawback_cents) AS commission_clawback_cents "
        "FROM ticket_sales s JOIN ticket_products p ON p.id = s.product_id "
        "WHERE (? IS NULL OR s.sold_on >= ?) AND (? IS NULL OR s.sold_on <= ?) "
        f"GROUP BY {key_sql} ORDER BY grp",
        (start, start, end, end),
    ).fetchall()
    finished: list[dict[str, object]] = []
    for row in rows:
        bucket = {"sales": int(row["sales"])}
        bucket.update({field: int(row[field]) for field in _MONEY_FIELDS})
        finished.append({"group": str(row["grp"]), **_finish_money(bucket)})
    return finished


def _revenue_by_day(
    conn: sqlite3.Connection, start: str | None, end: str | None
) -> list[dict[str, object]]:
    buckets: dict[str, dict[str, int]] = {}
    sale_rows = conn.execute(
        "SELECT sold_on AS grp, COUNT(*) AS sales, SUM(list_price_cents) AS list_price_cents, "
        "SUM(discount_cents) AS discount_cents, SUM(paid_cents) AS paid_cents, "
        "SUM(commission_cents) AS commission_cents FROM ticket_sales "
        "WHERE (? IS NULL OR sold_on >= ?) AND (? IS NULL OR sold_on <= ?) "
        "GROUP BY sold_on",
        (start, start, end, end),
    ).fetchall()
    for row in sale_rows:
        bucket = buckets.setdefault(str(row["grp"]), _blank_money())
        bucket["sales"] = int(row["sales"])
        for field in _MONEY_FIELDS[:4]:
            bucket[field] = int(row[field])
    refund_rows = conn.execute(
        "SELECT refunded_on AS grp, SUM(refund_cents) AS refund_cents, "
        "SUM(commission_clawback_cents) AS commission_clawback_cents FROM ticket_sales "
        "WHERE refunded_on IS NOT NULL AND (? IS NULL OR refunded_on >= ?) "
        "AND (? IS NULL OR refunded_on <= ?) GROUP BY refunded_on",
        (start, start, end, end),
    ).fetchall()
    for row in refund_rows:
        bucket = buckets.setdefault(str(row["grp"]), _blank_money())
        bucket["refund_cents"] = int(row["refund_cents"])
        bucket["commission_clawback_cents"] = int(row["commission_clawback_cents"])
    return [{"group": day, **_finish_money(buckets[day])} for day in sorted(buckets)]


def revenue(
    conn: sqlite3.Connection,
    *,
    by: str = "product",
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    grouping = validation.require_choice(by, "by", vocab.REVENUE_GROUPINGS)
    start_day, end_day = snowmaking_common.date_range(from_on, to_on)
    start = timeutil.format_date(start_day) if start_day else None
    end = timeutil.format_date(end_day) if end_day else None
    rows = (
        _revenue_by_day(conn, start, end)
        if grouping == "day"
        else _revenue_by_sale(conn, grouping, start, end)
    )
    totals = _blank_money()
    for row in rows:
        totals["sales"] += tc.num(row, "sales")
        for field in _MONEY_FIELDS:
            totals[field] += tc.num(row, field)
    return {
        "by": grouping,
        "from_on": start,
        "to_on": end,
        "rows": rows,
        "totals": _finish_money(totals),
    }
