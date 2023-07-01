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
from ridgeward import dining_common as dc
from ridgeward import timeutil
from ridgeward.banquet_common import deposit_schedule
from ridgeward.lodge_common import folio_totals
from ridgeward.retail_common import line_money
from ridgeward.vocab_commerce import AGE_BUCKETS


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
            "lodge", "deposit_ledger", int(lodge["bookings"]),
            int(lodge["total_cents"]), int(lodge["paid_cents"]),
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
    banquet_shortfall = 0
    for booking in banquet_rows:
        first_tranche = int(
            str(
                deposit_schedule(
                    int(booking["total_cents"]),
                    timeutil.parse_stored_datetime(str(booking["starts_at"])),
                )[0]["amount_cents"]
            )
        )
        banquet_shortfall += max(0, first_tranche - int(booking["paid_cents"]))
    rows.append(
        _exposure_row(
            "banquet", "deposit_ledger", len(banquet_rows),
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
                area, "no_payment_ledger", int(found["bookings"]),
                int(found["total_cents"]), 0, 0,
            )
        )
    totals = {
        field: sum(cc.num(row, field) for row in rows)
        for field in ("bookings", "total_cents", "paid_cents", "balance_cents",
                      "deposit_shortfall_cents")
    }
    return {
        "as_of": day,
        "rows": rows,
        "totals": totals,
        "attention": sum(
            1 for row in rows if cc.num(row, "deposit_shortfall_cents") > 0
        ),
    }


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


def _receivable_items(
    conn: sqlite3.Connection, anchor_day: str
) -> list[tuple[str, str, str, int]]:
    """Open balances as (area, code, service_day, balance_cents).

    Only areas with a payment ledger can state a receivable:
    lodge folios, banquet invoices, dining tabs, retail
    sales, and event fees. Booking totals without payments
    behind them are exposure, not receivables, and stay out.
    """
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
            int(tab["subtotal"]), int(tab["comp"]), int(tab["tax_bps"]),
            int(tab["tip_cents"]), int(tab["paid"]),
        )
        if money["balance_cents"] > 0:
            items.append(
                ("dining", str(tab["code"]), str(tab["day"]), money["balance_cents"])
            )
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
                int(line["quantity"]), int(line["unit_price_cents"]),
                int(line["unit_cost_cents"]), int(sale["discount_pct"]),
                int(line["tax_bps"]),
            )["total_cents"]
        if total - int(sale["paid"]) > 0:
            items.append(
                ("retail", str(sale["code"]), str(sale["day"]), total - int(sale["paid"]))
            )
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


def unused_value(
    conn: sqlite3.Connection,
    *,
    as_of: str | None = None,
    point_value_cents: int = 1,
) -> dict[str, object]:
    """Value guests hold but have not spent, by instrument.

    Loyalty points at the stated cent value, ticket-pass
    points at the same value for comparability, spa package
    sessions prorated from package price, and parking permits
    prorated over their remaining validity. Each row states
    what expires within thirty days of the anchor; any such
    value exits 1, because breakage should be a decision,
    not a surprise.
    """
    from datetime import timedelta

    from ridgeward import validation
    from ridgeward.loyalty_reports import liability

    anchor = cc.as_of_day(as_of)
    day = cc.day_text(anchor)
    horizon = cc.day_text(anchor + timedelta(days=30))
    value = validation.require_int(point_value_cents, "point_value_cents", minimum=0)
    loyalty = liability(conn, as_of=day, point_value_cents=value)
    rows: list[dict[str, object]] = [
        {
            "group": "loyalty_points",
            "units": cc.num(loyalty, "points_outstanding"),
            "value_cents": cc.num(loyalty, "liability_cents"),
            "expiring_units": cc.num(loyalty, "expiring_soon_points"),
            "expiring_value_cents": cc.num(loyalty, "expiring_soon_points") * value,
        }
    ]
    ticket = cc.query(
        conn,
        "SELECT COALESCE(SUM(points_balance), 0) AS units, "
        "COALESCE(SUM(CASE WHEN valid_until <= ? THEN points_balance ELSE 0 END), 0) "
        "AS expiring FROM ticket_passes WHERE status IN ('active', 'suspended') "
        "AND valid_until >= ? AND points_balance IS NOT NULL",
        (horizon, day),
    )[0]
    rows.append(
        {
            "group": "ticket_points",
            "units": int(ticket["units"]),
            "value_cents": int(ticket["units"]) * value,
            "expiring_units": int(ticket["expiring"]),
            "expiring_value_cents": int(ticket["expiring"]) * value,
        }
    )
    spa_units = spa_value = spa_expiring_units = spa_expiring_value = 0
    for package in cc.query(
        conn,
        "SELECT sessions_total, sessions_used, price_cents, expires_on "
        "FROM spa_packages WHERE status = 'active' AND expires_on >= ?",
        (day,),
    ):
        remaining = int(package["sessions_total"]) - int(package["sessions_used"])
        if remaining <= 0:
            continue
        worth = cc.per_unit(
            int(package["price_cents"]) * remaining, int(package["sessions_total"])
        )
        spa_units += remaining
        spa_value += worth
        if str(package["expires_on"]) <= horizon:
            spa_expiring_units += remaining
            spa_expiring_value += worth
    rows.append(
        {
            "group": "spa_sessions",
            "units": spa_units,
            "value_cents": spa_value,
            "expiring_units": spa_expiring_units,
            "expiring_value_cents": spa_expiring_value,
        }
    )
    permit_units = permit_value = permit_expiring_units = permit_expiring_value = 0
    for permit in cc.query(
        conn,
        "SELECT price_cents, valid_from, valid_until FROM parking_permits "
        "WHERE status = 'active' AND valid_until >= ?",
        (day,),
    ):
        valid_from = timeutil.parse_stored_date(str(permit["valid_from"]))
        valid_until = timeutil.parse_stored_date(str(permit["valid_until"]))
        span = (valid_until - valid_from).days + 1
        remaining_days = (valid_until - max(anchor, valid_from)).days + 1
        worth = cc.per_unit(int(permit["price_cents"]) * remaining_days, span)
        permit_units += 1
        permit_value += worth
        if str(permit["valid_until"]) <= horizon:
            permit_expiring_units += 1
            permit_expiring_value += worth
    rows.append(
        {
            "group": "parking_permits",
            "units": permit_units,
            "value_cents": permit_value,
            "expiring_units": permit_expiring_units,
            "expiring_value_cents": permit_expiring_value,
        }
    )
    totals = {
        field: sum(cc.num(row, field) for row in rows)
        for field in ("units", "value_cents", "expiring_units", "expiring_value_cents")
    }
    return {
        "as_of": day,
        "point_value_cents": value,
        "rows": rows,
        "totals": totals,
        "attention": 1 if totals["expiring_value_cents"] > 0 else 0,
    }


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
    from ridgeward import validation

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
