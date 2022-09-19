"""Dining reports: day summary, revenue with covers, and waste.

Every figure is an exact integer -- cents, covers, seats, units --
from batch aggregate queries, never a per-row lookup. Tax and tab
totals are recomputed per tab before grouping, because tax rounds
half up per tab and an aggregate-first sum would drift by cents
against the bills guests actually paid. Revenue counts paid tabs
on the day they closed; voided tabs contribute nothing but their
count, and comps and change are shown, not netted away silently.

Problem reports answer negative: a summary with low stock or
no-shows on the day, and any waste in the waste report's window,
exit 1 so the desk sees them in the exit code.
"""

from __future__ import annotations

import sqlite3

from ridgeward import dining_venues, records, timeutil, validation
from ridgeward.dining_common import as_of_date, date_range, num, ratio_round, tab_money
from ridgeward.vocab_dining import RESERVATION_STATUSES, REVENUE_GROUPINGS, WASTE_KINDS

_SUMMARY_SQL = (
    "WITH d AS (SELECT ? AS day) SELECT "
    "(SELECT COUNT(*) FROM dining_venues) AS venues_total, "
    "(SELECT COUNT(*) FROM dining_venues WHERE status = 'open') AS venues_open, "
    "(SELECT COUNT(*) FROM dining_venues WHERE status = 'seasonal') "
    "AS venues_seasonal, "
    "(SELECT COUNT(*) FROM dining_venues WHERE status = 'closed') AS venues_closed, "
    "(SELECT COALESCE(SUM(seats), 0) FROM dining_venues WHERE status = 'open') "
    "AS open_seats, "
    "(SELECT COUNT(*) FROM dining_items WHERE available = 1) AS items_available, "
    "(SELECT COUNT(*) FROM dining_items WHERE available = 0) AS items_86d, "
    "(SELECT COUNT(*) FROM dining_reservations, d "
    "WHERE date(starts_at) = d.day) AS reservations_on_day, "
    "(SELECT COALESCE(SUM(party_size), 0) FROM dining_reservations, d "
    "WHERE date(starts_at) = d.day AND status IN ('booked', 'seated', 'completed')) "
    "AS reserved_covers_on_day, "
    "(SELECT COUNT(*) FROM dining_reservations, d "
    "WHERE date(starts_at) = d.day AND status = 'no_show') AS no_shows_on_day, "
    "(SELECT COUNT(*) FROM dining_reservations, d "
    "WHERE date(starts_at) = d.day AND status = 'cancelled') "
    "AS cancellations_on_day, "
    "(SELECT COUNT(*) FROM dining_tabs WHERE status = 'open') AS tabs_open, "
    "(SELECT COALESCE(SUM(covers), 0) FROM dining_tabs WHERE status = 'open') "
    "AS open_covers, "
    "(SELECT COUNT(*) FROM dining_tabs, d WHERE status = 'paid' "
    "AND date(closed_at) = d.day) AS tabs_paid_on_day, "
    "(SELECT COALESCE(SUM(covers), 0) FROM dining_tabs, d WHERE status = 'paid' "
    "AND date(closed_at) = d.day) AS covers_on_day, "
    "(SELECT COUNT(*) FROM dining_tabs, d WHERE status = 'voided' "
    "AND date(closed_at) = d.day) AS tabs_voided_on_day, "
    "(SELECT COUNT(*) FROM dining_ingredients "
    "WHERE stock_units < par_units) AS low_stock_items, "
    "(SELECT COALESCE(SUM(par_units - stock_units), 0) FROM dining_ingredients "
    "WHERE stock_units < par_units) AS low_stock_shortfall_units, "
    "(SELECT COUNT(*) FROM dining_stock_movements, d "
    "WHERE date(occurred_at) = d.day AND kind IN "
    "('waste', 'spoilage', 'breakage', 'expired')) AS waste_events_on_day, "
    "(SELECT COALESCE(SUM(-delta_units), 0) FROM dining_stock_movements, d "
    "WHERE date(occurred_at) = d.day AND kind IN "
    "('waste', 'spoilage', 'breakage', 'expired')) AS waste_units_on_day, "
    "(SELECT COALESCE(SUM(cost_cents), 0) FROM dining_stock_movements, d "
    "WHERE date(occurred_at) = d.day AND kind IN "
    "('waste', 'spoilage', 'breakage', 'expired')) AS waste_cents_on_day, "
    "(SELECT COUNT(*) FROM dining_roster_shifts, d "
    "WHERE date(starts_at) = d.day) AS roster_shifts_on_day, "
    "(SELECT COUNT(DISTINCT member_id) FROM dining_roster_shifts, d "
    "WHERE date(starts_at) = d.day) AS roster_members_on_day"
)
_SUMMARY_FIELDS_TEXT = (
    "venues_total venues_open venues_seasonal venues_closed open_seats "
    "items_available items_86d reservations_on_day reserved_covers_on_day "
    "no_shows_on_day cancellations_on_day tabs_open open_covers "
    "tabs_paid_on_day covers_on_day tabs_voided_on_day low_stock_items "
    "low_stock_shortfall_units waste_events_on_day waste_units_on_day "
    "waste_cents_on_day roster_shifts_on_day roster_members_on_day"
)
_MONEY_FIELDS = (
    "subtotal_cents",
    "comp_cents",
    "tax_cents",
    "tip_cents",
    "total_cents",
    "paid_cents",
    "change_cents",
)


def _paid_tab_money(
    conn: sqlite3.Connection, start: str | None, end: str | None
) -> list[dict[str, object]]:
    """Paid tabs in a window with per-tab exact money recomputed."""
    rows = conn.execute(
        "SELECT t.id AS tab_pk, v.code AS venue_code, "
        "date(t.closed_at) AS closed_day, t.covers AS covers, "
        "t.tax_bps AS tax_bps, t.tip_cents AS tip_cents, "
        "(SELECT COALESCE(SUM(l.line_total_cents), 0) FROM dining_tab_lines l "
        "WHERE l.tab_id = t.id) AS subtotal_cents, "
        "(SELECT COALESCE(SUM(a.amount_cents), 0) FROM dining_tab_adjustments a "
        "WHERE a.tab_id = t.id AND a.kind = 'comp') AS comp_cents, "
        "(SELECT COALESCE(SUM(p.amount_cents), 0) FROM dining_tab_payments p "
        "WHERE p.tab_id = t.id) AS paid_cents "
        "FROM dining_tabs t JOIN dining_venues v ON v.id = t.venue_id "
        "WHERE t.status = 'paid' "
        "AND (? IS NULL OR date(t.closed_at) >= ?) "
        "AND (? IS NULL OR date(t.closed_at) <= ?) "
        "ORDER BY t.closed_at, t.id",
        (start, start, end, end),
    ).fetchall()
    tabs: list[dict[str, object]] = []
    for row in rows:
        money = tab_money(
            int(row["subtotal_cents"]),
            int(row["comp_cents"]),
            int(row["tax_bps"]),
            int(row["tip_cents"]),
            int(row["paid_cents"]),
        )
        tabs.append(
            {
                "venue_code": str(row["venue_code"]),
                "closed_day": str(row["closed_day"]),
                "covers": int(row["covers"]),
                "subtotal_cents": int(row["subtotal_cents"]),
                "comp_cents": int(row["comp_cents"]),
                "tax_cents": money["tax_cents"],
                "tip_cents": int(row["tip_cents"]),
                "total_cents": money["total_cents"],
                "paid_cents": int(row["paid_cents"]),
                "change_cents": money["change_cents"],
            }
        )
    return tabs


def summary(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    day = as_of_date(as_of)
    day_text = timeutil.format_date(day)
    row = conn.execute(_SUMMARY_SQL, (day_text,)).fetchone()
    report: dict[str, object] = {"as_of": day_text}
    for field in _SUMMARY_FIELDS_TEXT.split():
        report[field] = int(row[field])
    day_tabs = _paid_tab_money(conn, day_text, day_text)
    for field in _MONEY_FIELDS:
        report[f"{field}_on_day"] = sum(num(tab, field) for tab in day_tabs)
    by_status = dict.fromkeys(RESERVATION_STATUSES, 0)
    for status_row in conn.execute(
        "SELECT status, COUNT(*) AS n FROM dining_reservations "
        "WHERE date(starts_at) = ? GROUP BY status",
        (day_text,),
    ).fetchall():
        by_status[str(status_row["status"])] = int(status_row["n"])
    report["reservations_by_status_on_day"] = by_status
    covers = num(report, "covers_on_day")
    total = num(report, "total_cents_on_day")
    report["revenue_per_cover_cents_on_day"] = ratio_round(total, covers) if covers else 0
    report["attention"] = num(report, "low_stock_items") + num(report, "no_shows_on_day")
    return report


def _blank_bucket() -> dict[str, int]:
    return {"tabs": 0, "covers": 0, "waste_cents": 0, **dict.fromkeys(_MONEY_FIELDS, 0)}


def revenue(
    conn: sqlite3.Connection,
    *,
    by: str = "venue",
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Paid-tab revenue and covers by venue or by closing day.

    Waste cents for the same window ride along per group, so a
    venue's takings and its spoilage argue side by side.
    """
    grouping = validation.require_choice(by, "by", REVENUE_GROUPINGS)
    start_day, end_day = date_range(from_on, to_on)
    start = timeutil.format_date(start_day) if start_day else None
    end = timeutil.format_date(end_day) if end_day else None
    buckets: dict[str, dict[str, int]] = {}
    for tab in _paid_tab_money(conn, start, end):
        key = str(tab["venue_code"] if grouping == "venue" else tab["closed_day"])
        bucket = buckets.setdefault(key, _blank_bucket())
        bucket["tabs"] += 1
        bucket["covers"] += num(tab, "covers")
        for field in _MONEY_FIELDS:
            bucket[field] += num(tab, field)
    waste_key = "v.code" if grouping == "venue" else "date(mv.occurred_at)"
    waste_rows = conn.execute(
        f"SELECT {waste_key} AS grp, SUM(mv.cost_cents) AS waste_cents "
        "FROM dining_stock_movements mv "
        "JOIN dining_ingredients g ON g.id = mv.ingredient_id "
        "JOIN dining_venues v ON v.id = g.venue_id "
        "WHERE mv.kind IN ('waste', 'spoilage', 'breakage', 'expired') "
        "AND (? IS NULL OR date(mv.occurred_at) >= ?) "
        "AND (? IS NULL OR date(mv.occurred_at) <= ?) "
        f"GROUP BY {waste_key}",
        (start, start, end, end),
    ).fetchall()
    for waste_row in waste_rows:
        bucket = buckets.setdefault(str(waste_row["grp"]), _blank_bucket())
        bucket["waste_cents"] += int(waste_row["waste_cents"])
    rows: list[dict[str, object]] = []
    for key in sorted(buckets):
        bucket = buckets[key]
        rows.append(
            {
                "group": key,
                **bucket,
                "revenue_per_cover_cents": (
                    ratio_round(bucket["total_cents"], bucket["covers"]) if bucket["covers"] else 0
                ),
            }
        )
    totals = _blank_bucket()
    for bucket in buckets.values():
        for field in totals:
            totals[field] += bucket[field]
    return {
        "by": grouping,
        "from_on": start,
        "to_on": end,
        "rows": rows,
        "totals": {
            **totals,
            "revenue_per_cover_cents": (
                ratio_round(totals["total_cents"], totals["covers"]) if totals["covers"] else 0
            ),
        },
    }


def waste_report(
    conn: sqlite3.Connection,
    *,
    venue_code: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Waste, spoilage, breakage, and expiry by venue and kind."""
    venue_pk = records.record_id(dining_venues.get_venue(conn, venue_code)) if venue_code else None
    start_day, end_day = date_range(from_on, to_on)
    start = timeutil.format_date(start_day) if start_day else None
    end = timeutil.format_date(end_day) if end_day else None
    rows = conn.execute(
        "SELECT v.code AS venue_code, mv.kind AS kind, COUNT(*) AS events, "
        "SUM(-mv.delta_units) AS units, SUM(mv.cost_cents) AS cost_cents "
        "FROM dining_stock_movements mv "
        "JOIN dining_ingredients g ON g.id = mv.ingredient_id "
        "JOIN dining_venues v ON v.id = g.venue_id "
        "WHERE mv.kind IN ('waste', 'spoilage', 'breakage', 'expired') "
        "AND (? IS NULL OR g.venue_id = ?) "
        "AND (? IS NULL OR date(mv.occurred_at) >= ?) "
        "AND (? IS NULL OR date(mv.occurred_at) <= ?) "
        "GROUP BY v.code, mv.kind ORDER BY v.code, mv.kind",
        (venue_pk, venue_pk, start, start, end, end),
    ).fetchall()
    report_rows = [
        {
            "venue_code": str(row["venue_code"]),
            "kind": str(row["kind"]),
            "events": int(row["events"]),
            "units": int(row["units"]),
            "cost_cents": int(row["cost_cents"]),
        }
        for row in rows
    ]
    by_kind = dict.fromkeys(WASTE_KINDS, 0)
    for report_row in report_rows:
        by_kind[str(report_row["kind"])] += num(report_row, "cost_cents")
    return {
        "venue_code": venue_code.upper() if venue_code else None,
        "from_on": start,
        "to_on": end,
        "rows": report_rows,
        "events_total": sum(num(row, "events") for row in report_rows),
        "units_total": sum(num(row, "units") for row in report_rows),
        "waste_cents_total": sum(num(row, "cost_cents") for row in report_rows),
        "waste_cents_by_kind": by_kind,
    }
