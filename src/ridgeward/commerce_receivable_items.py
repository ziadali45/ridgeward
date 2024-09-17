"""Open-balance collectors behind the receivables ageing report.

Each area that carries a payment ledger states its open items
here -- lodge folios, banquet invoices, dining tabs, retail
sales, and event fees -- as (area, code, service day, balance
cents). ``commerce_receivables`` ages and buckets them; booking
totals without payments behind them are exposure, not
receivables, and stay out.
"""

from __future__ import annotations

import sqlite3

from ridgeward import commerce_common as cc
from ridgeward import dining_common as dc
from ridgeward.lodge_folio_totals import folio_totals
from ridgeward.retail_common import line_money

ReceivableItem = tuple[str, str, str, int]


def _lodge_items(conn: sqlite3.Connection) -> list[ReceivableItem]:
    """Open lodge folio balances past checkout."""
    items: list[ReceivableItem] = []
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


def _banquet_items(conn: sqlite3.Connection, anchor_day: str) -> list[ReceivableItem]:
    """Unpaid banquet invoice balances before the anchor day."""
    items: list[ReceivableItem] = []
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


def _dining_items(conn: sqlite3.Connection) -> list[ReceivableItem]:
    """Open dining tab balances after comps, tax, tip, and payments."""
    items: list[ReceivableItem] = []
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


def _retail_items(conn: sqlite3.Connection) -> list[ReceivableItem]:
    """Open retail sale balances after line totals and payments."""
    items: list[ReceivableItem] = []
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


def _event_items(conn: sqlite3.Connection) -> list[ReceivableItem]:
    """Unpaid event entry fees still owed."""
    items: list[ReceivableItem] = []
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


def receivable_items(conn: sqlite3.Connection, anchor_day: str) -> list[ReceivableItem]:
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
