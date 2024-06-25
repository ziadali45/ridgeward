"""Commerce receivables and unused guest value, split from exposure.

commerce_exposure keeps deposit exposure -- money promised
before service. This module looks the other way: balances
ageing past service across every area that carries a tab, and
the points and sessions guests hold but have not spent, each
figure exact cents or points on a stated anchor date."""

from __future__ import annotations

import sqlite3

from ridgeward import commerce_common as cc
from ridgeward import dining_common as dc
from ridgeward import timeutil
from ridgeward.lodge_folio_totals import folio_totals
from ridgeward.retail_common import line_money
from ridgeward.vocab_commerce import AGE_BUCKETS


def _lodge_items(conn: sqlite3.Connection) -> list[tuple[str, str, str, int]]:
    """Open lodge folio balances past checkout."""
    items: list[tuple[str, str, str, int]] = []
    for reservation in cc.query(
        conn,
        "SELECT * FROM lodge_reservations WHERE folio_status = 'open' "
        "AND status IN ('checked_out', 'cancelled', 'no_show') ORDER BY code",
    ):
        balance = folio_totals(conn, dict(reservation))["balance_cents"]
        if balance > 0:
            settled = str(reservation["settled_at"] or reservation["check_out_on"])
            items.append(("lodge", str(reservation["code"]), settled[:10], balance))
    return items


def _banquet_items(conn: sqlite3.Connection, anchor_day: str) -> list[tuple[str, str, str, int]]:
    """Unpaid banquet invoice balances before the anchor day."""
    items: list[tuple[str, str, str, int]] = []
    for booking in cc.query(
        conn,
        "SELECT b.code, date(b.starts_at) AS day, b.total_cents - "
        "(SELECT COALESCE(SUM(pay.amount_cents), 0) FROM banquet_payments pay "
        "WHERE pay.booking_id = b.id) AS balance FROM banquet_bookings b "
        "WHERE b.status IN ('confirmed', 'completed') AND date(b.starts_at) < ? "
        "ORDER BY b.code",
        (anchor_day,),
    ):
        if int(booking["balance"]) > 0:
            items.append(
                ("banquet", str(booking["code"]), str(booking["day"]), int(booking["balance"]))
            )
    return items


def _dining_items(conn: sqlite3.Connection) -> list[tuple[str, str, str, int]]:
    """Open dining tab balances after comps, tax, tip, and payments."""
    items: list[tuple[str, str, str, int]] = []
    for tab in cc.query(
        conn,
        "SELECT t.code, date(t.opened_at) AS day, t.tax_bps, t.tip_cents, "
        "(SELECT COALESCE(SUM(l.line_total_cents), 0) FROM dining_tab_lines l "
        "WHERE l.tab_id = t.id) AS subtotal, "
        "(SELECT COALESCE(SUM(a.amount_cents), 0) FROM dining_tab_adjustments a "
        "WHERE a.tab_id = t.id AND a.kind = 'comp') AS comp, "
        "(SELECT COALESCE(SUM(p.amount_cents), 0) FROM dining_tab_payments p "
        "WHERE p.tab_id = t.id) AS paid FROM dining_tabs t "
        "WHERE t.status = 'open' ORDER BY t.code",
    ):
        money = dc.tab_money(
            int(tab["subtotal"]),
            int(tab["comp"]),
            int(tab["tax_bps"]),
            int(tab["tip_cents"]),
            int(tab["paid"]),
        )
        if money["balance_cents"] > 0:
            items.append(("dining", str(tab["code"]), str(tab["day"]), money["balance_cents"]))
    return items


def _retail_items(conn: sqlite3.Connection) -> list[tuple[str, str, str, int]]:
    """Open retail sale balances after line totals and payments."""
    items: list[tuple[str, str, str, int]] = []
    for sale in cc.query(
        conn,
        "SELECT v.id, v.code, date(v.opened_at) AS day, v.discount_pct, "
        "(SELECT COALESCE(SUM(p.amount_cents), 0) FROM retail_sale_payments p "
        "WHERE p.sale_id = v.id) AS paid FROM retail_sales v "
        "WHERE v.status = 'open' ORDER BY v.code",
    ):
        total = 0
        for line in cc.query(
            conn,
            "SELECT quantity, unit_price_cents, unit_cost_cents, tax_bps "
            "FROM retail_sale_lines WHERE sale_id = ?",
            (int(sale["id"]),),
        ):
            total += line_money(
                int(line["quantity"]),
                int(line["unit_price_cents"]),
                int(line["unit_cost_cents"]),
                int(sale["discount_pct"]),
                int(line["tax_bps"]),
            )["total_cents"]
        if total - int(sale["paid"]) > 0:
            items.append(("retail", str(sale["code"]), str(sale["day"]), total - int(sale["paid"])))
    return items


def _event_items(conn: sqlite3.Connection) -> list[tuple[str, str, str, int]]:
    """Unpaid event entry fees still owed."""
    items: list[tuple[str, str, str, int]] = []
    for entry in cc.query(
        conn,
        "SELECT code, entered_on, fee_due_cents - fee_paid_cents AS balance "
        "FROM event_entries WHERE fee_due_cents > fee_paid_cents "
        "AND status IN ('entered', 'waitlisted', 'checked_in') ORDER BY code",
    ):
        items.append(
            ("events", str(entry["code"]), str(entry["entered_on"]), int(entry["balance"]))
        )
    return items


def _receivable_items(conn: sqlite3.Connection, anchor_day: str) -> list[tuple[str, str, str, int]]:
    """Open balances as (area, code, service_day, balance_cents).

    Only areas with a payment ledger can state a receivable:
    lodge folios, banquet invoices, dining tabs, retail
    sales, and event fees. Booking totals without payments
    behind them are exposure, not receivables, and stay out.
    """
    return (
        _lodge_items(conn)
        + _banquet_items(conn, anchor_day)
        + _dining_items(conn)
        + _retail_items(conn)
        + _event_items(conn)
    )


def receivables_ageing(
    conn: sqlite3.Connection,
    *,
    as_of: str | None = None,
) -> dict[str, object]:
    """Open balances aged from service, bucketed like refunds.

    Each item states its area, code, service day, age, and
    exact balance; rows roll items up per area with the same
    0-7/8-30/31-90/91-plus buckets refund ageing uses, so the
    two reports read side by side. Balances past ninety days
    exit 1.
    """
    anchor = cc.as_of_day(as_of)
    items: list[dict[str, object]] = []
    per_area: dict[str, dict[str, dict[str, int]]] = {}
    combined = cc.blank_buckets(AGE_BUCKETS)
    attention = 0
    for area, code, service_day, balance in _receivable_items(conn, cc.day_text(anchor)):
        age = (anchor - timeutil.parse_stored_date(service_day)).days
        label = cc.age_bucket(age)
        buckets = per_area.setdefault(area, cc.blank_buckets(AGE_BUCKETS))
        buckets[label]["count"] += 1
        buckets[label]["cents"] += balance
        combined[label]["count"] += 1
        combined[label]["cents"] += balance
        attention += 1 if age > 90 else 0
        items.append(
            {
                "area": area,
                "code": code,
                "service_day": service_day,
                "age_days": age,
                "bucket": label,
                "balance_cents": balance,
            }
        )
    items.sort(key=lambda item: (-int(str(item["age_days"])), str(item["code"])))
    rows = [
        {
            "area": area,
            "items": sum(bucket["count"] for bucket in buckets.values()),
            "balance_cents": sum(bucket["cents"] for bucket in buckets.values()),
            "buckets": cc.bucket_rows(buckets),
        }
        for area, buckets in sorted(per_area.items())
    ]
    return {
        "as_of": cc.day_text(anchor),
        "rows": rows,
        "items": items,
        "totals": {
            "items": len(items),
            "balance_cents": sum(cc.num(item, "balance_cents") for item in items),
            "buckets": cc.bucket_rows(combined),
        },
        "attention": attention,
    }
