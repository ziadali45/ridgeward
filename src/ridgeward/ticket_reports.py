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
_MONEY_FIELDS = (
    "list_price_cents",
    "discount_cents",
    "paid_cents",
    "commission_cents",
    "refund_cents",
    "commission_clawback_cents",
)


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
    return [
        {"group": day, **_finish_money(buckets[day])} for day in sorted(buckets)
    ]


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


def gate_report(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    start_day, end_day = snowmaking_common.date_range(from_on, to_on)
    first = start_day or end_day or timeutil.today_utc()
    last = end_day or start_day or timeutil.today_utc()
    start = timeutil.format_date(first)
    end = timeutil.format_date(last)
    rows = conn.execute(
        "SELECT g.id AS gate_id, g.code AS gate_code, z.code AS zone_code, "
        "g.status AS status, COUNT(sc.id) AS scans, "
        "COALESCE(SUM(sc.result = 'accepted'), 0) AS accepted, "
        "COALESCE(SUM(sc.result = 'refused'), 0) AS refused, "
        "COALESCE(SUM(sc.duplicate), 0) AS duplicates, "
        "COALESCE(SUM(sc.points_deducted), 0) AS points_deducted "
        "FROM ticket_gates g JOIN zones z ON z.id = g.zone_id "
        "LEFT JOIN ticket_scans sc ON sc.gate_id = g.id "
        "AND date(sc.scanned_at) BETWEEN ? AND ? "
        "GROUP BY g.id ORDER BY g.code",
        (start, end),
    ).fetchall()
    reasons: dict[int, dict[str, int]] = {}
    for reason_row in conn.execute(
        "SELECT gate_id, reason, COUNT(*) AS n FROM ticket_scans "
        "WHERE result = 'refused' AND date(scanned_at) BETWEEN ? AND ? "
        "GROUP BY gate_id, reason ORDER BY reason",
        (start, end),
    ).fetchall():
        reasons.setdefault(int(reason_row["gate_id"]), {})[str(reason_row["reason"])] = int(
            reason_row["n"]
        )
    gates: list[dict[str, object]] = []
    for row in rows:
        gates.append(
            {
                "gate_code": str(row["gate_code"]),
                "zone_code": str(row["zone_code"]),
                "status": str(row["status"]),
                "scans": int(row["scans"]),
                "accepted": int(row["accepted"]),
                "refused": int(row["refused"]),
                "duplicates": int(row["duplicates"]),
                "points_deducted": int(row["points_deducted"]),
                "refusal_reasons": reasons.get(int(row["gate_id"]), {}),
            }
        )
    return {
        "from_on": start,
        "to_on": end,
        "gates": gates,
        "scans_total": sum(tc.num(gate, "scans") for gate in gates),
        "accepted_total": sum(tc.num(gate, "accepted") for gate in gates),
        "refusals_total": sum(tc.num(gate, "refused") for gate in gates),
        "duplicates_total": sum(tc.num(gate, "duplicates") for gate in gates),
    }


def expiring(
    conn: sqlite3.Connection, *, as_of: str | None = None, within_days: int = 7
) -> list[dict[str, object]]:
    day = terrain_common.as_of_date(as_of)
    window = validation.require_int(
        within_days, "within_days", minimum=0, maximum=vocab.MAX_EXPIRING_WITHIN_DAYS
    )
    horizon = day + timedelta(days=window)
    rows = conn.execute(
        "SELECT pa.code AS pass_code, pa.holder_name AS holder_name, "
        "p.code AS product_code, p.kind AS product_kind, pa.valid_until AS valid_until, "
        "pa.points_balance AS points_balance FROM ticket_passes pa "
        "JOIN ticket_products p ON p.id = pa.product_id "
        "WHERE pa.status = 'active' AND pa.valid_until >= ? AND pa.valid_until <= ? "
        "ORDER BY pa.valid_until, pa.code",
        (timeutil.format_date(day), timeutil.format_date(horizon)),
    ).fetchall()
    return [
        {
            "pass_code": str(row["pass_code"]),
            "holder_name": str(row["holder_name"]),
            "product_code": str(row["product_code"]),
            "product_kind": str(row["product_kind"]),
            "valid_until": str(row["valid_until"]),
            "days_remaining": (
                timeutil.parse_stored_date(str(row["valid_until"])) - day
            ).days,
            "points_balance": row["points_balance"],
        }
        for row in rows
    ]


def points_liability(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    """Outstanding points and what honouring them would cost.

    Liability cents value each pass at the unused share of what its
    holder paid. Points left on passes whose window has closed are
    forfeited, reported separately, and owed to nobody.
    """
    day = terrain_common.as_of_date(as_of)
    rows = conn.execute(
        "SELECT p.code AS product_code, pa.points_initial AS points_initial, "
        "pa.points_balance AS points_balance, s.paid_cents AS paid_cents "
        "FROM ticket_passes pa JOIN ticket_products p ON p.id = pa.product_id "
        "JOIN ticket_sales s ON s.pass_id = pa.id "
        "WHERE pa.status IN ('active', 'suspended') AND pa.points_balance > 0 "
        "AND pa.valid_until >= ? ORDER BY p.code",
        (timeutil.format_date(day),),
    ).fetchall()
    by_product: dict[str, dict[str, object]] = {}
    for row in rows:
        bucket = by_product.setdefault(
            str(row["product_code"]),
            {
                "product_code": str(row["product_code"]),
                "passes": 0,
                "points_outstanding": 0,
                "liability_cents": 0,
            },
        )
        bucket["passes"] = tc.num(bucket, "passes") + 1
        bucket["points_outstanding"] = tc.num(bucket, "points_outstanding") + int(
            row["points_balance"]
        )
        bucket["liability_cents"] = tc.num(bucket, "liability_cents") + tc.pro_rata_cents(
            int(row["paid_cents"]), int(row["points_balance"]), int(row["points_initial"])
        )
    forfeited = conn.execute(
        "SELECT COALESCE(SUM(points_balance), 0) AS points FROM ticket_passes "
        "WHERE status IN ('active', 'suspended') AND points_balance IS NOT NULL "
        "AND valid_until < ?",
        (timeutil.format_date(day),),
    ).fetchone()
    products = [by_product[code] for code in sorted(by_product)]
    return {
        "as_of": timeutil.format_date(day),
        "passes": sum(tc.num(bucket, "passes") for bucket in products),
        "points_outstanding": sum(
            tc.num(bucket, "points_outstanding") for bucket in products
        ),
        "liability_cents": sum(tc.num(bucket, "liability_cents") for bucket in products),
        "expired_points_forfeited": int(forfeited["points"]),
        "by_product": products,
    }
