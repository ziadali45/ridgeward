"""Commerce exposure reports: money promised, owed, and unused.

Yield looks backward at capacity; exposure looks forward at
obligations -- deposits not yet covered, balances ageing
past service, points and sessions guests hold but have not
spent, and the booked pipeline by service month. Every
figure is exact cents or points on a stated anchor date.
"""

from __future__ import annotations

import sqlite3

from ridgeward import commerce_common as cc
from ridgeward import timeutil
from ridgeward.banquet_common import deposit_schedule


def _banquet_shortfall(banquet_rows: list[sqlite3.Row]) -> int:
    """Deposit shortfall against each booking's first tranche.

    Banquet has no stored deposit-due figure, so the first
    scheduled tranche is re-derived per booking and any
    unpaid part of it is the exposure.
    """
    shortfall = 0
    for booking in banquet_rows:
        first_tranche = int(
            str(
                deposit_schedule(
                    int(booking["total_cents"]),
                    timeutil.parse_stored_datetime(str(booking["starts_at"])),
                )[0]["amount_cents"]
            )
        )
        shortfall += max(0, first_tranche - int(booking["paid_cents"]))
    return shortfall


def deposit_exposure(
    conn: sqlite3.Connection,
    *,
    as_of: str | None = None,
) -> dict[str, object]:
    """Live future bookings: totals, paid, balance, deposit shortfall.

    Lodge and banquet keep payment ledgers, so their paid and
    shortfall figures are exact: lodge against deposit due,
    banquet against the first 25 percent tranche. Spa, tours,
    school, kids, and events state booking totals with no
    payment ledger behind them, labelled as such, rather than
    inventing a paid figure. Any deposit shortfall exits 1.
    """
    anchor = cc.as_of_day(as_of)
    day = cc.day_text(anchor)
    rows: list[dict[str, object]] = []
    lodge = cc.query(
        conn,
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(room_total_cents), 0) AS total_cents, "
        "COALESCE(SUM(deposit_due_cents), 0) AS deposit_due_cents, "
        "COALESCE(SUM(deposit_paid_cents), 0) AS paid_cents, "
        "COALESCE(SUM(MAX(0, deposit_due_cents - deposit_paid_cents)), 0) "
        "AS shortfall_cents FROM lodge_reservations "
        "WHERE status IN ('held', 'confirmed') AND check_in_on >= ?",
        (day,),
    )[0]
    rows.append(
        _exposure_row(
            "lodge",
            "deposit_ledger",
            int(lodge["bookings"]),
            int(lodge["total_cents"]),
            int(lodge["paid_cents"]),
            int(lodge["shortfall_cents"]),
        )
    )
    banquet_rows = cc.query(
        conn,
        "SELECT b.total_cents, b.starts_at, "
        "(SELECT COALESCE(SUM(pay.amount_cents), 0) FROM banquet_payments pay "
        "WHERE pay.booking_id = b.id) AS paid_cents FROM banquet_bookings b "
        "WHERE b.status IN ('enquiry', 'confirmed') AND date(b.starts_at) >= ?",
        (day,),
    )
    banquet_shortfall = _banquet_shortfall(banquet_rows)
    rows.append(
        _exposure_row(
            "banquet",
            "deposit_ledger",
            len(banquet_rows),
            sum(int(row["total_cents"]) for row in banquet_rows),
            sum(int(row["paid_cents"]) for row in banquet_rows),
            banquet_shortfall,
        )
    )
    unledgered = (
        (
            "spa",
            "SELECT COUNT(*) AS bookings, COALESCE(SUM(total_cents), 0) AS total_cents "
            "FROM spa_bookings WHERE status IN ('booked', 'confirmed') "
            "AND date(starts_at) >= ?",
        ),
        (
            "school",
            "SELECT COUNT(*) AS bookings, COALESCE(SUM(total_cents), 0) AS total_cents "
            "FROM lesson_bookings WHERE status IN ('booked', 'confirmed') "
            "AND date(starts_at) >= ?",
        ),
        (
            "tours",
            "SELECT COUNT(*) AS bookings, COALESCE(SUM(b.total_cents), 0) AS total_cents "
            "FROM tour_bookings b JOIN tour_departures t ON t.id = b.departure_id "
            "WHERE b.status = 'booked' AND date(t.starts_at) >= ?",
        ),
        (
            "kids",
            "SELECT COUNT(*) AS bookings, COALESCE(SUM(total_cents), 0) AS total_cents "
            "FROM kids_enrolments WHERE status = 'enrolled' AND session_date >= ?",
        ),
        (
            "events",
            "SELECT COUNT(*) AS bookings, "
            "COALESCE(SUM(fee_due_cents - fee_paid_cents), 0) AS total_cents "
            "FROM event_entries WHERE status IN ('entered', 'waitlisted') "
            "AND entered_on >= ?",
        ),
    )
    for area, sql in unledgered:
        found = cc.query(conn, sql, (day,))[0]
        rows.append(
            _exposure_row(
                area,
                "no_payment_ledger",
                int(found["bookings"]),
                int(found["total_cents"]),
                0,
                0,
            )
        )
    totals = cc.row_totals(
        rows,
        (
            "bookings",
            "total_cents",
            "paid_cents",
            "balance_cents",
            "deposit_shortfall_cents",
        ),
    )
    return cc.window_payload(
        rows, totals, cc.attention_over(rows, "deposit_shortfall_cents", 0), as_of=day
    )


def _exposure_row(
    area: str, basis: str, bookings: int, total: int, paid: int, shortfall: int
) -> dict[str, object]:
    """One exposure row: balance and coverage derive once, here."""
    return {
        "area": area,
        "basis": basis,
        "bookings": bookings,
        "total_cents": total,
        "paid_cents": paid,
        "balance_cents": total - paid,
        "deposit_shortfall_cents": shortfall,
        "coverage_bps": cc.bps(paid, total),
    }
