"""Ticket gate, expiry, and points-liability reports.

Gate scans with their refusals, passes about to expire, and the
points still owed to pass holders -- exact integers from batch
aggregate queries, never a per-row lookup. Summary and revenue
stay in ``ticket_reports``. A gate report with refusals and
passes about to expire answer negative, as documented there.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import snowmaking_common, terrain_common, timeutil, validation
from ridgeward import ticketing_common as tc
from ridgeward import vocab_ticketing as vocab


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
            "days_remaining": (timeutil.parse_stored_date(str(row["valid_until"])) - day).days,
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
        "points_outstanding": sum(tc.num(bucket, "points_outstanding") for bucket in products),
        "liability_cents": sum(tc.num(bucket, "liability_cents") for bucket in products),
        "expired_points_forfeited": int(forfeited["points"]),
        "by_product": products,
    }
